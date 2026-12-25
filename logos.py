"""Choose a Telegram logo by catalog brand, never by category."""

import re

# A distinct fallback emoji for each logo lets us recover the mapping from
# getStickerSet without relying on Telegram preserving the upload order.
BRANDS = {
    "capcut": "✂", "hma": "🛡",
    "claude": "🟠", "googlegemini": "✨", "applemusic": "🍎", "spotify": "🎵",
    "openai": "🤖", "paypal": "💳", "linkedin": "💼", "primevideo": "📺",
    "expressvpn": "🔒", "protonvpn": "🔐", "steam": "🎮", "adobe": "🔴",
    "museai": "🟣",
    "autodesk": "📐", "coursera": "🎓", "figma": "🎨", "microsoft": "💻",
    "notion": "📝", "udemy": "📚", "windows": "🔷", "surfshark": "🦈",
    "canva": "🖌", "duolingo": "🦉", "nordvpn": "🏔", "youtube": "▶",
    "jetbrains": "🧠", "elevenlabs": "🎙", "unity": "🎲", "edx": "📖",
}


PAYMENTS = {"binance": "🟡", "upi": "📲"}
PACK_EMOJIS = {**BRANDS, **PAYMENTS}


def brand_slug(item):
    brand = str(item.get("brand") or "").lower().strip()
    words = re.sub(r"[^a-z0-9]+", " ", str(item.get("name") or "").lower())
    # HMA is the VPN vendor. Android and PC alone are not brand names.
    for field in (brand, words, item.get("key")):
        label = re.sub(r"[^a-z0-9]+", " ", str(field or "").lower())
        if re.search(r"\bcap ?cut(?:pro)?\b", label):
            return "capcut"
        if re.search(r"\b(?:h ?m ?a|hide ?my ?ass|key hama)(?:vpn)?\b", label):
            return "hma"
    # The catalog sometimes returns "amazon" for the misspelling "Prime Vedio".
    if brand == "amazonprimevideo" or re.search(r"\bprime (video|vedio)\b", words):
        return "primevideo"
    if brand in BRANDS:
        return brand
    for term, slug in (
        ("chat ?gpt|codex|openai", "openai"), ("gemini", "googlegemini"),
        ("muse ?ai", "museai"), ("apple music", "applemusic"), ("express ?vpn", "expressvpn"),
        ("proton ?vpn", "protonvpn"), ("nord ?vpn", "nordvpn"),
        ("pay ?pal", "paypal"), ("eleven ?labs", "elevenlabs"),
    ):
        if re.search(r"\b(?:" + term + r")\b", words):
            return slug
    return next((word for word in words.split() if word in BRANDS), "")


def display_slots(settings):
    # Keep presentation choices in the existing emoji_slots JSONB column.
    # Preserve these keys on slot edits, but never render them as emoji.
    slots = (settings or {}).get("emoji_slots")
    return dict(slots) if isinstance(slots, dict) else {}


def show_stock(settings):
    return display_slots(settings).get("_show_stock", True) is not False


def include_sold_out(settings):
    # Existing selections default to visible too, without rewriting their flags.
    return display_slots(settings).get("_include_sold_out", True) is not False


def show_prices(settings):
    return display_slots(settings).get("_show_prices", True) is not False


def show_usdt(settings):
    return display_slots(settings).get("_show_usdt", True) is not False


def reseller_mode(settings):
    return display_slots(settings).get("_reseller") is True


def show_payments(settings):
    return display_slots(settings).get("_show_payments", True) is not False


def with_logos(items, settings):
    """Store-supplied IDs outrank generated logos. Manual overrides win at render time."""
    pack = display_slots(settings).get("_brand_pack")
    if not isinstance(pack, dict) or not pack or settings.get("auto_logos") is False:
        return items
    result = []
    for item in items:
        entry = pack.get(brand_slug(item))
        if not item.get("brand_emoji_id") and isinstance(entry, dict):
            doc = str(entry.get("id", ""))
            if doc.isdecimal() and len(doc) <= 19 and 0 < int(doc) < 2**63:
                item = dict(item, brand_emoji_id=doc, pack_logo=True,
                            brand_fallback=entry.get("fallback"))
        result.append(item)
    return result


LAYOUTS = {"spaced": "Spaced", "compact": "Compact", "stacked": "Two lines"}


def layout_mode(settings):
    mode = display_slots(settings).get("_layout")
    return mode if isinstance(mode, str) and mode in LAYOUTS else "spaced"


def display_names(settings):
    names = display_slots(settings).get("_names")
    return dict(names) if isinstance(names, dict) else {}
