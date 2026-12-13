import asyncio
import re

_VIDEO_ID = re.compile(r"[a-zA-Z0-9_-]{11}")


def youtube_video_url(video_id: str) -> str | None:
    if _VIDEO_ID.fullmatch(video_id):
        return f"https://www.youtube.com/watch?v={video_id}"
    return None


def _search_videos(query: str, limit: int) -> list[dict]:
    from yt_dlp import YoutubeDL

    with YoutubeDL({
        "quiet": True,
        "no_warnings": True,
        "extract_flat": "in_playlist",
        "skip_download": True,
        "socket_timeout": 10,
        "retries": 1,
        "extractor_retries": 0,
    }) as downloader:
        playlist = downloader.extract_info(f"ytsearch{limit}:{query}", download=False)
        results, seen = [], set()
        for entry in (playlist or {}).get("entries") or ():
            if not isinstance(entry, dict):
                continue
            video_id = entry.get("id")
            url = youtube_video_url(video_id) if isinstance(video_id, str) else None
            title = entry.get("title")
            if not url or url in seen or not isinstance(title, str) or not title.strip():
                continue
            seen.add(url)
            results.append({
                "title": title.strip()[:300], "url": url,
                "channel": entry.get("channel") or entry.get("uploader"),
                "duration_seconds": entry.get("duration"),
            })
            if len(results) == limit:
                break
        return results


async def search_youtube_videos(query: str, limit: int) -> list[dict]:
    return await asyncio.to_thread(_search_videos, query, limit)
