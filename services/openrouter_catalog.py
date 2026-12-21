"""Real-time OpenRouter model catalog with in-memory TTL caching."""
import asyncio
import time
from typing import Any

from external.openrouter import get_image_models, get_models, get_video_models
from log import logger
from services.model_capabilities import output_modalities

DEFAULT_CACHE_TTL_SECONDS = 300.0

_cache_lock = asyncio.Lock()
_cached_entries: list[dict[str, Any]] | None = None
_cached_by_id: dict[str, dict[str, Any]] = {}
_cached_at: float = 0.0


def clear_catalog_cache() -> None:
    """Reset the in-memory OpenRouter catalog cache (useful for tests)."""
    global _cached_entries, _cached_by_id, _cached_at
    _cached_entries = None
    _cached_by_id = {}
    _cached_at = 0.0


def _build_entries(
    catalog: list[dict[str, Any]],
    video_catalog: list[dict[str, Any]] | None = None,
    image_catalog: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    catalog_by_id = {
        item["id"].strip(): item
        for item in (catalog or [])
        if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"].strip()
    }
    video_by_id = {
        item["id"].strip(): item
        for item in (video_catalog or [])
        if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"].strip()
    }
    image_by_id = {
        item["id"].strip(): item
        for item in (image_catalog or [])
        if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"].strip()
    }

    all_ids = sorted(set(catalog_by_id) | set(video_by_id) | set(image_by_id))
    entries: list[dict[str, Any]] = []
    for openrouter_id in all_ids:
        remote = catalog_by_id.get(openrouter_id)
        video = video_by_id.get(openrouter_id)
        image = image_by_id.get(openrouter_id)

        metadata: dict[str, Any] = {}
        pricing: dict[str, Any] = {}

        if remote:
            metadata["catalog"] = {k: v for k, v in remote.items() if k != "pricing"}
            if isinstance(remote.get("pricing"), dict):
                pricing.update(remote["pricing"])
        if video:
            metadata["video"] = video
            if isinstance(video.get("pricing_skus"), dict):
                pricing["video_skus"] = video["pricing_skus"]
        if image:
            metadata["image"] = image

        name = (
            (remote.get("name") if remote else None)
            or (video.get("name") if video else None)
            or (image.get("name") if image else None)
            or openrouter_id
        )
        modalities = output_modalities(metadata)
        context_length = remote.get("context_length") if remote else None

        entries.append(
            {
                "openrouter_id": openrouter_id,
                "name": str(name).strip() or openrouter_id,
                "output_modalities": modalities,
                "context_length": context_length,
                "pricing": pricing,
                "metadata": metadata,
            }
        )

    entries.sort(key=lambda item: (item["name"].casefold(), item["openrouter_id"].casefold()))
    return entries


async def fetch_openrouter_catalog(
    *,
    force_refresh: bool = False,
    ttl_seconds: float = DEFAULT_CACHE_TTL_SECONDS,
) -> list[dict[str, Any]]:
    """Return normalized OpenRouter models, using an in-memory TTL cache."""
    global _cached_entries, _cached_by_id, _cached_at

    now = time.monotonic()
    if (
        not force_refresh
        and _cached_entries is not None
        and (now - _cached_at) < ttl_seconds
    ):
        return _cached_entries

    async with _cache_lock:
        now = time.monotonic()
        if (
            not force_refresh
            and _cached_entries is not None
            and (now - _cached_at) < ttl_seconds
        ):
            return _cached_entries

        results = await asyncio.gather(
            get_models(),
            get_video_models(),
            get_image_models(),
            return_exceptions=True,
        )
        catalog_res, video_res, image_res = results

        if isinstance(catalog_res, BaseException):
            raise catalog_res

        if isinstance(video_res, BaseException):
            await logger.warn("OpenRouterCatalog", "VideoCatalogFetchFailed", str(video_res))
            video_catalog = None
        else:
            video_catalog = video_res

        if isinstance(image_res, BaseException):
            await logger.warn("OpenRouterCatalog", "ImageCatalogFetchFailed", str(image_res))
            image_catalog = None
        else:
            image_catalog = image_res

        entries = _build_entries(catalog_res, video_catalog, image_catalog)
        _cached_entries = entries
        _cached_by_id = {entry["openrouter_id"]: entry for entry in entries}
        _cached_at = time.monotonic()
        return entries


def _public_entry(entry: dict[str, Any]) -> dict[str, Any]:
    pricing = entry.get("pricing") or {}
    return {
        "openrouter_id": entry["openrouter_id"],
        "name": entry["name"],
        "output_modalities": entry["output_modalities"],
        "context_length": entry.get("context_length"),
        "prompt_price": pricing.get("prompt"),
        "completion_price": pricing.get("completion"),
    }


async def search_openrouter_models(
    *,
    q: str = "",
    output_modality: str | None = None,
    limit: int = 100,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Search cached/live OpenRouter models by query and output modality."""
    entries = await fetch_openrouter_catalog(force_refresh=force_refresh)

    filtered = entries
    if output_modality:
        modality = output_modality.strip().lower()
        filtered = [
            entry for entry in filtered
            if modality in entry["output_modalities"]
        ]

    tokens = [token for token in q.strip().casefold().split() if token]
    if tokens:
        matched = []
        for entry in filtered:
            haystack = f"{entry['name']} {entry['openrouter_id']}".casefold()
            if all(token in haystack for token in tokens):
                matched.append(entry)
        # Prioritize exact prefix/id matches so common queries surface at the top.
        needle = q.strip().casefold()
        matched.sort(
            key=lambda entry: (
                not entry["openrouter_id"].casefold().startswith(needle),
                not entry["name"].casefold().startswith(needle),
                entry["name"].casefold(),
                entry["openrouter_id"].casefold(),
            )
        )
        filtered = matched

    total = len(filtered)
    items = [_public_entry(entry) for entry in filtered[:limit]]
    return {
        "items": items,
        "total": total,
        "cached": not force_refresh,
    }


async def find_openrouter_model(openrouter_id: str) -> dict[str, Any] | None:
    """Look up a single model entry by exact openrouter_id, refreshing if absent."""
    target = openrouter_id.strip()
    if not target:
        return None

    await fetch_openrouter_catalog(force_refresh=False)
    entry = _cached_by_id.get(target)
    if entry is not None:
        return entry

    # Model might have been released after the cache was populated; refresh once.
    await fetch_openrouter_catalog(force_refresh=True)
    return _cached_by_id.get(target)


async def get_available_openrouter_ids() -> set[str] | None:
    """Return all openrouter_ids currently listed by OpenRouter, or None if unreachable."""
    try:
        entries = await fetch_openrouter_catalog(force_refresh=False)
    except Exception as error:
        await logger.warn("OpenRouterCatalog", "AvailabilityCheckFailed", str(error))
        return None
    return {entry["openrouter_id"] for entry in entries}
