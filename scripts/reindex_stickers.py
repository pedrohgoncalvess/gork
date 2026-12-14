"""Populate the search index for archived stickers."""

import argparse
import asyncio
import base64
import os
import subprocess
from collections import Counter
from io import BytesIO

from httpx import HTTPStatusError
from PIL import Image, ImageOps
from sqlalchemy import select, update

from database.connection import PgConnection
from database.models.content import Media, Message
from s3 import S3Client


media_table = Media.__table__
message_table = Message.__table__
media_columns = media_table.c
message_columns = message_table.c


def read_local_text(data):
    lines = []
    with Image.open(BytesIO(data)) as sticker:
        last_frame = getattr(sticker, "n_frames", 1) - 1
        for frame in sorted({0, last_frame // 2, last_frame}):
            sticker.seek(frame)
            foreground = sticker.convert("RGBA")
            background = Image.new("RGBA", foreground.size, "white")
            background.alpha_composite(foreground)
            image = ImageOps.autocontrast(background.convert("L"))
            if max(image.size) < 768:
                scale = 768 / max(image.size)
                image = image.resize(tuple(max(1, round(value * scale)) for value in image.size),
                                     Image.Resampling.LANCZOS)
            buffer = BytesIO()
            ImageOps.expand(image, border=12, fill=255).save(buffer, format="PNG")
            output = subprocess.run(
                ["tesseract", "stdin", "stdout", "-l", "por+eng", "--psm", "11", "tsv"],
                input=buffer.getvalue(), capture_output=True, check=True, timeout=15,
                env={**os.environ, "OMP_THREAD_LIMIT": "1"},
            ).stdout.decode("utf-8")
            current = {}
            for entry in output.splitlines()[1:]:
                fields = entry.split("\t", 11)
                if len(fields) == 12 and fields[0] == "5" and float(fields[10]) >= 50 and fields[11].strip():
                    current.setdefault(tuple(fields[2:5]), []).append(fields[11].strip())
            for words in current.values():
                line = " ".join(words)
                if line not in lines and sum(char.isalnum() for char in line) >= 3:
                    lines.append(line)
    return "\n".join(lines)


async def pending_stickers(limit, ocr_only):
    pending = media_columns.description.is_(None) if ocr_only else media_columns.description_embedding.is_(None)
    latest = (
        select(media_columns.id, message_columns.id.label("message_pk"), message_columns.message_id,
               message_columns.user_id, message_columns.group_id)
        .join(message_table, message_columns.media_id == media_columns.id)
        .where(media_columns.type == "sticker", pending,
               message_columns.deleted_at.is_(None), message_columns.user_id.is_not(None))
        .distinct(media_columns.id)
        .order_by(media_columns.id, message_columns.id.desc())
        .subquery()
    )
    async with PgConnection() as db:
        return (await db.execute(select(latest).order_by(latest.c.message_pk.desc()).limit(limit))).all()


async def index_sticker(row, storage, ocr_only):
    try:
        async with PgConnection() as db:
            media = (await db.execute(select(media_table).where(media_columns.id == row.id))).one_or_none()
            if media is None:
                return "skipped"
            already_indexed = media.description is not None if ocr_only else media.description_embedding is not None
            if already_indexed:
                return "skipped"
            data = b""
            if not ocr_only or not media.description:
                data = base64.b64decode(await storage.get_image_base64(media.bucket, media.path))
            if ocr_only:
                description = await asyncio.to_thread(read_local_text, data)
                fields = {"description": description} if description else {}
                pending = media_columns.description.is_(None)
            else:
                from agents.describe_video.agent import describe_sticker
                from services.save_media import sticker_index_fields

                visual = await describe_sticker(db, row.user_id, row.message_id, data, row.group_id)
                if not visual:
                    return "no_description"
                description = "\n".join(dict.fromkeys(filter(None, (media.description, visual))))
                fields = await sticker_index_fields(
                    db, row.user_id, row.message_id, data, row.group_id, description,
                )
                pending = media_columns.description_embedding.is_(None)
            if not fields:
                return "no_description"
            saved = await db.execute(update(media_table).where(
                media_columns.id == row.id, pending,
            ).values(**fields).returning(media_columns.id))
            await db.commit()
            if saved.scalar_one_or_none() is None:
                return "skipped"
            return "indexed" if ocr_only or fields["description_embedding"] is not None else "no_embedding"
    except HTTPStatusError as error:
        return f"HTTP {error.response.status_code}"
    except Exception as error:
        return type(error).__name__


async def backfill(limit, concurrency, ocr_only):
    rows = await pending_stickers(limit, ocr_only)
    print(f"Pending stickers selected: {len(rows)}", flush=True)
    if not rows:
        return 0
    storage = S3Client()
    await storage.connect()
    counts = Counter()
    for offset in range(0, len(rows), concurrency):
        batch = rows[offset:offset + concurrency]
        results = await asyncio.gather(*(index_sticker(row, storage, ocr_only) for row in batch))
        counts.update(results)
        if offset == 0 or (offset // concurrency + 1) % 10 == 0:
            print(dict(counts), flush=True)
        # Stop after systemic failures instead of queuing requests for the entire archive.
        if counts.total() >= 12 and not (counts["indexed"] or counts["skipped"] or counts["no_description"]):
            break
    print(dict(counts), flush=True)
    completed = counts["indexed"] + counts["skipped"] + (counts["no_description"] if ocr_only else 0)
    return int(completed != len(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--concurrency", type=int, default=4)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--ocr-only", action="store_true", help="Extract text locally with Tesseract.")
    mode.add_argument("--vision", action="store_true", help="Use the configured vision and embedding providers.")
    args = parser.parse_args()
    if args.limit < 1 or not 1 <= args.concurrency <= 8:
        parser.error("Use a positive limit and a concurrency between 1 and 8.")
    raise SystemExit(asyncio.run(backfill(args.limit, args.concurrency, args.ocr_only)))


if __name__ == "__main__":
    main()
