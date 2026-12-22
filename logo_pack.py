"""Explicit admin action only. Create or reuse one public custom emoji set."""
import asyncio
import http.client
import json
import re

import httpx

from logos import BRANDS

# Slugs that have moved or disappeared from the current Simple Icons CDN.
LEGACY = {
    "openai": "#10A37F", "linkedin": "#0A66C2", "primevideo": "#1A98FF",
    "adobe": "#FF0000", "microsoft": "#0078D4", "windows": "#0078D4",
    "canva": "#00C4CC",
}


class PackError(Exception):
    """An error message safe to show to the admin."""


def icon_url(slug):
    if slug in LEGACY:
        return f"https://cdn.jsdelivr.net/npm/simple-icons@11.15.0/icons/{slug}.svg"
    return f"https://cdn.simpleicons.org/{slug}"


def icon_png(slug, markup):
    from resvg_py import svg_to_bytes
    # Rebuild from path data only. Never render third-party links or resources.
    path = re.search(r'<path\s+d="([MmLlHhVvCcSsQqTtAaZzEe0-9.,+\s-]+)"', markup)
    fill = re.search(r'fill="(#[a-fA-F0-9]{6})"', markup)
    if not path or len(markup) > 150000:
        raise PackError(f"{slug} logo format invalid.")
    color = LEGACY.get(slug) or (fill.group(1) if fill else "#161616")
    # Neutral badge keeps black or white marks readable in both Telegram themes.
    bg = "#182433" if color.upper() in ("#FFFFFF", "#66DEB1", "#1ED760", "#58CC02", "#00C4CC") else "#FFFFFF"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="-3 -3 30 30">'
           f'<rect x="-3" y="-3" width="30" height="30" rx="7" fill="{bg}"/>'
           f'<path d="{path.group(1)}" fill="{color}"/></svg>')
    return svg_to_bytes(svg_string=svg, skip_system_fonts=True)


async def download_icons(client):
    limit = asyncio.Semaphore(4)

    async def download(slug):
        async with limit:
            response = await client.get(icon_url(slug), timeout=12)
            response.raise_for_status()
            return slug, await asyncio.to_thread(icon_png, slug, response.text)

    results = await asyncio.gather(*(download(s) for s in BRANDS), return_exceptions=True)
    icons = dict(item for item in results if isinstance(item, tuple))
    if not icons:
        raise PackError("Logo download fail. Simple Icons access check karke retry karo.")
    return icons


def _telegram(token, method, fields, files=None):
    # Use a token-free URL for multipart encoding. Avoid HTTPX INFO logs of
    # the real Bot API path, which contains the bot token.
    request = httpx.Request("POST", "https://api.telegram.org/", data=fields, files=files)
    connection = http.client.HTTPSConnection("api.telegram.org", timeout=45)
    try:
        connection.request("POST", f"/bot{token}/{method}", body=request.read(),
                           headers={"Content-Type": request.headers["content-type"]})
        payload = json.loads(connection.getresponse().read())
    finally:
        connection.close()
    if payload.get("ok"):
        return payload["result"]
    description = payload.get("description", "").lower()
    if (method == "getStickerSet" and payload.get("error_code") == 400
            and any(reason in description for reason in (
                "stickerset_invalid", "sticker set not found", "sticker set name is invalid"))):
        return None
    if payload.get("error_code") == 429:
        raise PackError("Telegram limit laga hai. Thodi der baad sync karo.")
    raise PackError(f"Telegram {method} fail ({payload.get('error_code')}). "
                    "Admin account se control bot ko /start bhejo aur retry karo.")


def pack_entries(sticker_set):
    if not sticker_set or sticker_set.get("sticker_type") != "custom_emoji":
        raise PackError("Telegram logo pack abhi nahi mila. Dobara sync karo.")
    slugs = {emoji: slug for slug, emoji in BRANDS.items()}
    entries = {}
    for sticker in sticker_set["stickers"]:
        alt = sticker.get("emoji") or ""
        slug = slugs.get(alt.replace("\ufe0f", ""))
        doc = str(sticker.get("custom_emoji_id") or "")
        if slug and doc.isdecimal() and len(doc) <= 19 and 0 < int(doc) < 2**63:
            entries[slug] = {"id": doc, "fallback": alt}
    if not entries:
        raise PackError("Telegram se logo IDs nahi mili. Dobara sync karo.")
    return entries


async def sync_pack(client, token, admin_id, username):
    name = f"ProductLogosV1_by_{username}"
    if not re.fullmatch("[a-zA-Z][a-zA-Z0-9_]{0,63}", name) or "__" in name:
        raise PackError("Bot username ke saath valid Telegram pack name nahi bana.")

    async def api(method, data, files=None):
        return await asyncio.to_thread(_telegram, token, method, data, files)

    current = await api("getStickerSet", {"name": name})
    if current is None:
        icons = await download_icons(client)
        files, stickers = {}, []
        for slug, png in icons.items():
            files[slug] = (slug + ".png", png, "image/png")
            stickers.append({"sticker": "attach://" + slug, "format": "static",
                             "emoji_list": [BRANDS[slug]], "keywords": [slug]})
        await api("createNewStickerSet", {
            "name": name, "user_id": str(admin_id), "title": "Product Logos",
            "sticker_type": "custom_emoji", "stickers": json.dumps(stickers),
        }, files)
        current = await api("getStickerSet", {"name": name})
    return pack_entries(current), name
