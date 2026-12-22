"""Automatic premium slot emojis + automatic product logo icons.

Anup ko kuch manually set nahi karna padta:
- Slot premium emojis known custom-emoji packs se auto-fetch hote hain
  (bot.py Telethon se pack documents laata hai; yahan sirf pure matching
  logic hai taaki mock documents se test ho sake).
- Har product line ka logo icon automatic: manual brand emoji override
  > store catalog ka brand_emoji_id (animated logo) > brand keyword
  unicode icon > category icon > default product icon.

Manual settings hamesha jeet-ti hain; auto sirf khaali jagah bharta hai.
Fetch fail / Premium na ho to saaf unicode fallback - poster kabhi
emoji ki wajah se crash nahi hota.
"""

import re

# Store bot theme wale packs (theme.py DEFAULT_PACKS + LOGO_PACKS).
AUTO_PACKS = (
    "FinanceEmoji", "NewsEmoji", "EffectEmoji", "VariousAnimations9",
    "TONEmoji", "ApplicationEmoji", "streaming_emojis",
)

# Slot -> alt-emoji matches, pehla sabse best. Pack document ka alt
# (jo unicode emoji us custom emoji ko represent karta hai) inse match
# hota hai. Variation selector (U+FE0F) ignore hota hai.
SLOT_MATCH = {
    "header": ["🔥", "💥", "🚀", "⭐", "🌟", "✨"],
    "category": ["🏷️", "🏷", "📂", "🗂️", "🗂", "📁", "🔖", "📋"],
    "product": ["🛍️", "🛍", "🛒", "🎁", "📦", "🏪"],
    "price": ["💎", "💠", "💰", "💵", "🪙", "💲", "💸"],
    "stock": ["✅", "✔️", "✔", "☑️", "🟢", "👍"],
    "low_stock": ["⚠️", "⚠", "🚨", "❗", "⏳", "🔴"],
    "sold_out": ["❌", "✖️", "✖", "🚫", "⛔", "🛑"],
    "footer": ["🛒", "🛍️", "🛍", "💬", "📣", "🤖"],
}

# Kaunsa pack pehle try ho, per slot (store theme THEME_PREF jaisa).
SLOT_PACK_PREF = {
    "header": ["EffectEmoji", "VariousAnimations9", "FinanceEmoji"],
    "category": ["FinanceEmoji", "NewsEmoji", "ApplicationEmoji"],
    "product": ["FinanceEmoji", "EffectEmoji", "ApplicationEmoji"],
    "price": ["FinanceEmoji", "TONEmoji", "EffectEmoji"],
    "stock": ["VariousAnimations9", "EffectEmoji"],
    "low_stock": ["VariousAnimations9", "EffectEmoji", "NewsEmoji"],
    "sold_out": ["VariousAnimations9", "EffectEmoji"],
    "footer": ["FinanceEmoji", "EffectEmoji", "ApplicationEmoji"],
}

# Canonical unicode fallback per slot (render.EMOJI_SLOTS se sync rakho;
# yahan duplicate isliye hai taaki ye module render par depend na kare).
SLOT_FALLBACK = {
    "header": "🔥", "category": "🏷️", "product": "🛍️", "price": "💎",
    "stock": "✅", "low_stock": "⚠️", "sold_out": "❌", "footer": "🛒",
}


def _base(emoji):
    """Variation selector hatao taaki 🏷️ aur 🏷 ek hi maane jayein."""
    return str(emoji or "").replace("️", "").strip()


def _doc_id_alt(doc):
    """Mock/Telethon document -> (id, alt) ya (None, '')."""
    if isinstance(doc, dict):
        doc_id = doc.get("id", doc.get("document_id"))
        alt = doc.get("alt", "")
    elif isinstance(doc, (list, tuple)) and len(doc) == 2:
        doc_id, alt = doc
    else:
        doc_id = getattr(doc, "id", None)
        alt = ""
        for attr in getattr(doc, "attributes", None) or []:
            alt = getattr(attr, "alt", "") or alt
            if alt:
                break
    try:
        doc_id = int(doc_id)
    except (TypeError, ValueError):
        return None, ""
    return (doc_id if doc_id > 0 else None), _base(alt)


def match_auto_slots(pack_documents):
    """{pack_name: [documents]} -> {slot: {"id", "fallback"}}.

    Har slot ke liye best alt-emoji pehle, phir preferred pack order.
    Jo slot match na ho woh result me nahi aata (unicode fallback chalega).
    """
    packs = {}
    for pack, docs in (pack_documents or {}).items():
        entries = []
        for doc in docs or []:
            doc_id, alt = _doc_id_alt(doc)
            if doc_id and alt:
                entries.append((doc_id, alt))
        if entries:
            packs[pack] = entries
    slots = {}
    for slot, wanted in SLOT_MATCH.items():
        order = [p for p in SLOT_PACK_PREF.get(slot, []) if p in packs]
        order += [p for p in AUTO_PACKS if p in packs and p not in order]
        order += [p for p in packs if p not in order]
        found = None
        for alt in wanted:
            alt = _base(alt)
            for pack in order:
                hit = next((doc_id for doc_id, a in packs[pack] if a == alt),
                           None)
                if hit:
                    found = hit
                    break
            if found:
                break
        if found:
            slots[slot] = {"id": str(found),
                           "fallback": SLOT_FALLBACK[slot]}
    return slots


def merge_slots(manual_slots, auto_slots):
    """Manual override hamesha jeet-ta hai; auto khaali slots bharta hai."""
    merged = dict(auto_slots or {})
    merged.update(manual_slots or {})
    return merged


# ---------- automatic product logo icons (unicode) ----------

# Supplier/admin spelling mistakes (store theme TYPOS jaisi).
TYPOS = {
    "linkdin": "linkedin", "linkedn": "linkedin", "likedin": "linkedin",
    "spotfy": "spotify", "spotifi": "spotify", "netflx": "netflix",
    "chatgtp": "chatgpt", "chat gtp": "chatgpt", "gemni": "gemini",
    "canvaa": "canva", "youtub": "youtube", "crunchyrol": "crunchyroll",
    "capct": "capcut", "duolngo": "duolingo", "microsft": "microsoft",
}

# Brand keyword -> unicode logo icon. Longest keyword pehle match hota
# hai, isliye "prime video" hamesha "prime" se pehle jeet-ta hai.
BRAND_ICONS = {
    # AI tools
    "chatgpt": "🤖", "chat gpt": "🤖", "openai": "🤖", "codex": "🤖",
    "gpt": "🤖", "gemini": "✨", "claude": "🟠", "midjourney": "⛵",
    "perplexity": "🔍", "microsoft copilot": "🤖", "copilot": "🤖",
    "grok": "🤖", "deepseek": "🐋", "leonardo": "🎨", "runway": "🎬",
    "elevenlabs": "🎙️", "cursor": "🖱️", "replit": "💻",
    # Streaming / video
    "netflix": "🍿", "prime video": "📺", "amazon prime": "📺",
    "disney": "🏰", "hotstar": "⭐", "crunchyroll": "🍥",
    "youtube": "▶️", "hbo": "🎭", "hulu": "📺", "paramount": "⛰️",
    "discovery": "🌍", "zee5": "📺", "sonyliv": "📺", "jiocinema": "📺",
    "plex": "📺", "vimeo": "🎬", "twitch": "🟣",
    # Music
    "spotify": "🎵", "apple music": "🍎", "gaana": "🎵", "deezer": "🎧",
    "tidal": "🌊", "soundcloud": "☁️", "audible": "🎧",
    # Design / software
    "capcut": "✂️", "canva": "🎨", "adobe photoshop": "🖼️",
    "photoshop": "🖼️", "adobe premiere": "🎞️", "premiere": "🎞️",
    "adobe illustrator": "✒️", "illustrator": "✒️", "adobe": "🅰️",
    "figma": "🎨", "notion": "📝", "grammarly": "✍️", "autodesk": "📐",
    "microsoft office": "📄", "office 365": "📄", "office": "📄",
    "windows": "🪟", "microsoft": "🪟", "google": "🌐", "apple": "🍎",
    "icloud": "☁️", "hotmail": "📧", "outlook": "📧", "gmail": "📧",
    "dropbox": "📦", "trello": "📋", "asana": "📋", "airtable": "🗂️",
    "slack": "💬", "zoom": "📹", "github": "🐙",
    # VPN / security
    "nordvpn": "🔒", "surfshark": "🦈", "expressvpn": "🔐",
    "proton": "🔐", "vpn": "🔒", "kaspersky": "🛡️", "norton": "🛡️",
    "antivirus": "🛡️",
    # Learning
    "duolingo": "🦉", "udemy": "🎓", "coursera": "🎓", "edx": "🎓",
    "skillshare": "🎨",
    # Social
    "telegram": "✈️", "instagram": "📸", "facebook": "🔵",
    "tiktok": "🎶", "discord": "🎮", "linkedin": "💼",
    "whatsapp": "💬", "twitter": "🐦", "reddit": "👽",
    "snapchat": "👻", "pinterest": "📌",
    # Gaming / shopping
    "steam": "🎮", "xbox": "🎮", "playstation": "🎮", "roblox": "🧱",
    "pubg": "🎯", "valorant": "🎯", "fortnite": "🎮", "amazon": "📦",
}

CATEGORY_ICONS = {
    "ai tools": "🤖", "ai": "🤖", "music": "🎵", "streaming": "📺",
    "video": "🎬", "gaming": "🎮", "games": "🎮", "social": "📱",
    "software": "💻", "vpn": "🔒", "education": "🎓", "learning": "🎓",
    "design": "🎨", "other": "🛍️",
}

DEFAULT_PRODUCT_ICON = "🛍️"


def _normalise_text(text):
    text = str(text or "").lower()
    text = re.sub(r"[_\-]+", " ", text)
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    return " ".join(text.split())


def brand_icon_for(item):
    """Product -> (unicode icon, source).

    source: "brand" (keyword match) | "category" | "default".
    Brand naam/key se match hota hai, category se kabhi brand guess
    nahi hota - galat logo se behtar hai category icon.
    """
    item = item or {}
    hay = _normalise_text(f"{item.get('name', '')} {item.get('key', '')}")
    for bad, good in TYPOS.items():
        hay = hay.replace(bad, good)
    for keyword in sorted(BRAND_ICONS, key=len, reverse=True):
        if keyword in hay:
            return BRAND_ICONS[keyword], "brand"
    category = _normalise_text(item.get("category"))
    for keyword in sorted(CATEGORY_ICONS, key=len, reverse=True):
        if keyword and keyword in category:
            return CATEGORY_ICONS[keyword], "category"
    return DEFAULT_PRODUCT_ICON, "default"


def logo_source(item, brand_emojis=None, auto_logos=True):
    """Ek product ke logo ka source: manual | store | brand | category |
    default. Panel Status counts ke liye."""
    item = item or {}
    if (brand_emojis or {}).get(item.get("key")):
        return "manual"
    if auto_logos and item.get("brand_emoji_id"):
        return "pack" if item.get("pack_logo") else "store"
    if auto_logos:
        return brand_icon_for(item)[1]
    return "default"


def logo_source_counts(items, brand_emojis=None, auto_logos=True):
    counts = {}
    for item in items or []:
        source = logo_source(item, brand_emojis, auto_logos)
        counts[source] = counts.get(source, 0) + 1
    return counts


def logo_counts_text(counts):
    labels = {"pack": "pack logo", "manual": "manual", "store": "store logo",
              "brand": "auto icon", "category": "category icon",
              "default": "default"}
    parts = [f"{labels[k]} {counts[k]}" for k in
             ("manual", "store", "pack", "brand", "category", "default")
             if counts.get(k)]
    return " · ".join(parts) if parts else "-"
