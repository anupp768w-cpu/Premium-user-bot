"""Explicit admin action only. Create or reuse one public custom emoji set."""
import asyncio
import http.client
import json
import re
from pathlib import Path

import httpx

from logos import BRANDS, PACK_EMOJIS, PAYMENTS

ICON_FILE = Path(__file__).with_name("brand_icons.json")


class PackError(Exception):
    """An error message safe to show to the admin."""


def icon_png(slug, markup):
    from resvg_py import svg_to_bytes
    # Rebuild from path data only. Never render third-party links or resources.
    path = re.search(r'<path\s+d="([MmLlHhVvCcSsQqTtAaZzEe0-9.,+\s-]+)"', markup)
    fill = re.search(r'fill="(#[a-fA-F0-9]{6})"', markup)
    if not path or len(markup) > 150000:
        raise PackError(f"{slug} logo format invalid.")
    color = fill.group(1) if fill else "#161616"
    # Neutral badge keeps black or white marks readable in both Telegram themes.
    bg = "#182433" if color.upper() in ("#FFFFFF", "#66DEB1", "#1ED760", "#58CC02", "#00C4CC") else "#FFFFFF"
    mark = f'<path d="{path.group(1)}" fill="{color}"/>'
    if slug == "microsoft":
        # The monochrome mark is indistinguishable from Windows at emoji size.
        mark = "".join(
            f'<rect x="{x}" y="{y}" width="11.4" height="11.4" fill="{fill}"/>'
            for x, y, fill in ((0, 0, "#F25022"), (12.6, 0, "#7FBA00"),
                               (0, 12.6, "#00A4EF"), (12.6, 12.6, "#FFB900")))
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="-3 -3 30 30">'
           f'<rect x="-3" y="-3" width="30" height="30" rx="7" fill="{bg}"/>'
           f'{mark}</svg>')
    return svg_to_bytes(svg_string=svg, skip_system_fonts=True)


def payment_png(slug):
    """Telegram custom emoji artwork, with contrast in dark and light themes."""
    from resvg_py import svg_to_bytes

    # Binance mark from Simple Icons. UPI uses the orange/green mark from
    # https://commons.wikimedia.org/wiki/File:UPI-Logo-vector.svg
    if slug == "binance":
        bg = "#171B24"
        mark = ('<path fill="#F0B90B" transform="translate(10 10) scale(3.33333)" '
                'd="M12 0l7.35 7.35-2.72 2.72L12 5.43l-4.63 4.64-2.72-2.72Z'
                'M0 12l2.72-2.72L5.44 12l-2.72 2.72Z'
                'M9.28 12L12 9.28 14.72 12 12 14.72Z'
                'M18.56 12l2.72-2.72L24 12l-2.72 2.72Z'
                'M12 24l-7.35-7.35 2.72-2.72L12 18.57l4.63-4.64 2.72 2.72Z"/>')
    elif slug == "upi":
        bg = "#FFFFFF"
        mark = ('<g transform="translate(55 8) scale(.865)">'
                '<path fill="#27803B" d="M0 0l24.414 48.553-51.322 48.54Z"/>'
                '<path fill="#E9661C" d="M-17.114 0l24.396 48.553-51.343 48.54Z"/></g>')
    else:
        raise ValueError("Unknown payment mark")
    return svg_to_bytes(svg_string=(
        '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">'
        f'<rect width="100" height="100" rx="22" fill="{bg}"/>{mark}</svg>'),
        skip_system_fonts=True)


def pack_images(slugs):
    """Prepare the full batch locally before changing the Telegram pack."""
    assets = json.loads(ICON_FILE.read_text(encoding="utf-8"))
    return {slug: payment_png(slug) if slug in PAYMENTS else icon_png(slug, assets[slug])
            for slug in slugs}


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
    slugs = {emoji: slug for slug, emoji in PACK_EMOJIS.items()}
    entries = {}
    for sticker in sticker_set["stickers"]:
        alt = sticker.get("emoji") or ""
        slug = slugs.get(alt.replace("\ufe0f", ""))
        doc = str(sticker.get("custom_emoji_id") or "")
        if slug and doc.isdecimal() and len(doc) <= 19 and 0 < int(doc) < 2**63:
            entries[slug] = {"id": doc, "fallback": alt}
    return entries


async def sync_pack(token, admin_id, username):
    name = f"ProductLogosV1_by_{username}"
    if not re.fullmatch("[a-zA-Z][a-zA-Z0-9_]{0,63}", name) or "__" in name:
        raise PackError("Bot username ke saath valid Telegram pack name nahi bana.")

    async def api(method, data, files=None):
        return await asyncio.to_thread(_telegram, token, method, data, files)

    def sticker(slug):
        return {"sticker": "attach://" + slug, "format": "static",
                "emoji_list": [PACK_EMOJIS[slug]], "keywords": [slug]}

    owner = {"name": name, "user_id": str(admin_id)}
    current = await api("getStickerSet", {"name": name})
    existing = pack_entries(current) if current is not None else {}
    # Upgrade old packs in place, even if both payment marks already exist.
    missing = [slug for slug in (*PAYMENTS, *BRANDS) if slug not in existing]
    if not missing:
        return existing, name
    icons = await asyncio.to_thread(pack_images, missing)
    files = {slug: (slug + ".png", png, "image/png") for slug, png in icons.items()}
    if current is None:
        await api("createNewStickerSet", {
            **owner, "title": "Product Logos", "sticker_type": "custom_emoji",
            "stickers": json.dumps([sticker(slug) for slug in icons]),
        }, files)
    else:
        for index, slug in enumerate(missing):
            if index:
                await asyncio.sleep(1)
            try:
                await api("addStickerToSet", {
                    **owner, "sticker": json.dumps(sticker(slug)),
                }, {slug: files[slug]})
            except PackError:
                # Do not continue through Telegram limits. Save confirmed
                # progress, then let the next explicit sync resume.
                if not index:
                    raise
                break

    entries = pack_entries(await api("getStickerSet", {"name": name}))
    if not entries:
        raise PackError("Telegram se logo IDs nahi mili. Dobara sync karo.")
    return {**existing, **entries}, name
