"""Download and normalize images from public search results."""
import asyncio
from io import BytesIO
from ipaddress import ip_address
import socket

import httpx
from PIL import Image, ImageOps


_MAX_BYTES = 8 * 1024 * 1024
_MAX_PIXELS = 16_000_000
_MAX_REDIRECTS = 3


class PublicImageUnavailable(ValueError):
    pass


async def _public_address(url: httpx.URL) -> str:
    default_port = {"http": 80, "https": 443}.get(url.scheme)
    if not default_port or not url.host or url.userinfo or url.port not in (None, default_port):
        raise PublicImageUnavailable("Invalid image URL")

    records = await asyncio.get_running_loop().getaddrinfo(
        url.raw_host.decode("ascii"), default_port, type=socket.SOCK_STREAM,
    )
    addresses = {ip_address(record[4][0]) for record in records}
    if not addresses or any(not address.is_global or address.is_multicast for address in addresses):
        raise PublicImageUnavailable("Image hostname did not resolve exclusively to public addresses")
    return str(min(addresses, key=lambda address: (address.version, int(address))))


async def _read_image(url: httpx.URL) -> bytes:
    for _ in range(_MAX_REDIRECTS + 1):
        # Pin the validated address while preserving the original HTTP host and TLS identity.
        address = await _public_address(url)
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=6) as client:
            async with client.stream(
                "GET", url.copy_with(host=address),
                headers={"Host": url.netloc.decode("ascii"), "Accept-Encoding": "identity"},
                extensions={"sni_hostname": url.raw_host.decode("ascii")},
            ) as response:
                if response.is_redirect and response.headers.get("location"):
                    url = url.join(response.headers["location"])
                    continue
                response.raise_for_status()
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    raise PublicImageUnavailable("Unexpected image transfer encoding")
                data = bytearray()
                async for chunk in response.aiter_raw():
                    if len(data) + len(chunk) > _MAX_BYTES:
                        raise PublicImageUnavailable("Image exceeds the download size limit")
                    data.extend(chunk)
                return bytes(data)
    raise PublicImageUnavailable("Too many image redirects")


def _as_jpeg(data: bytes) -> bytes:
    with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP", "GIF")) as image:
        if image.width * image.height > _MAX_PIXELS:
            raise PublicImageUnavailable("Image exceeds the pixel limit")
        picture = ImageOps.exif_transpose(image)
        picture.thumbnail((1280, 1280))
        if picture.has_transparency_data:
            rgba = picture.convert("RGBA")
            picture = Image.new("RGB", rgba.size, "white")
            picture.paste(rgba, mask=rgba.getchannel("A"))
        else:
            picture = picture.convert("RGB")
        output = BytesIO()
        picture.save(output, "JPEG", quality=88)
        return output.getvalue()


async def download_public_image(url: str) -> bytes:
    try:
        async with asyncio.timeout(12):
            data = await _read_image(httpx.URL(url))
            return await asyncio.to_thread(_as_jpeg, data)
    except PublicImageUnavailable:
        raise
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise PublicImageUnavailable("Image could not be downloaded or decoded") from error
