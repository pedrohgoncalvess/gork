from urllib.parse import urlsplit

import httpx
import trafilatura
from firecrawl import Firecrawl
from firecrawl.v2.utils.error_handler import WebsiteNotSupportedError

from utils import get_env_var


def _public_link(value: object) -> str | None:
    if not isinstance(value, str) or not value or any(char.isspace() for char in value):
        return None
    try:
        url = urlsplit(value)
    except ValueError:
        return None
    if url.scheme in {"http", "https"} and url.hostname and url.username is None:
        return value
    return None


async def search_web_images(query: str, limit: int, *, api_key: str | None = None) -> list[dict]:
    # Use the API directly to preserve imageUrl and the safe-search flag on the pinned SDK version.
    async with httpx.AsyncClient(timeout=18) as client:
        response = await client.post(
            "https://api.firecrawl.dev/v2/search",
            headers={"Authorization": f"Bearer {api_key}"} if api_key else None,
            json={"query": query, "sources": ["images"], "limit": limit, "safe": True, "timeout": 15000},
        )
        response.raise_for_status()
    result = response.json()
    if not result.get("success"):
        raise ValueError("Image search returned an unsuccessful response")

    images, seen = [], set()
    for item in (result.get("data") or {}).get("images") or []:
        if not isinstance(item, dict):
            continue
        image_url = _public_link(item.get("imageUrl"))
        if not image_url or image_url in seen:
            continue
        seen.add(image_url)
        title = item.get("title")
        images.append({
            "title": title.strip()[:300] if isinstance(title, str) else "",
            "image_url": image_url, "source_url": _public_link(item.get("url")),
        })
        if len(images) == limit:
            break
    return images


def get_url_content(url: str) -> str:
    try:
        firecrawl = Firecrawl(api_key=get_env_var("FIRECRAWL_KEY"))
        content = firecrawl.scrape(url, formats=["html"])
        extracted_text = trafilatura.extract(content.html)
        return extracted_text
    except WebsiteNotSupportedError:
        return ""
