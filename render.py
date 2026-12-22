"""Premium list rendering: plain text + Telegram formatting entities.

Layout (divided sections, exactly ONE product per line, no URL anywhere):

    🔥 Cuppons Store — Live Prices
    ━━━━━━━━━━━━━━━━━━
    🏷️ AI Tools
    🤖 ChatGPT Plus 1M — 💎 1.615 USDT · ✅ 12 in stock
    🛍️ CapCut Pro 30D — 💎 3.00 USDT · ⚠️ Low stock · only 3 left

    🏷️ Music
    🎵 Spotify 3 Months — 💎 0.50 USDT · ❌ Sold out
    ━━━━━━━━━━━━━━━━━━
    🛒 Buy here: @TheCupponsStoreBot
    Prices update live · stock limited — order before it sells out!

Premium (custom) emojis: each slot / brand emoji stores a document_id plus
the unicode fallback character that was in Anup's message. Rendering puts
the fallback character in the text and a custom_emoji entity over it, so
Premium accounts see the premium emoji and everyone else (or an unset
slot) sees a clean unicode emoji. Entity offsets/lengths are UTF-16 code
units, as Telegram requires.
"""

import json
import re

from logos import show_stock as stock_visible
from autoemoji import brand_icon_for
from catalog import LOW_STOCK_AT, CatalogError, format_price, stock_label, strip_urls

DEFAULT_BOT_USERNAME = "TheCupponsStoreBot"
DIVIDER = "━━━━━━━━━━━━━━━━━━"
FOOTER_MODES = ("bot", "own", "bio", "custom", "none")

EMOJI_SLOTS = {
    "header": "🔥",
    "category": "🏷️",
    "product": "🛍️",
    "price": "💎",
    "stock": "✅",
    "low_stock": "⚠️",
    "sold_out": "❌",
    "footer": "🛒",
}

# Rotating BIG sale headlines (unicode bold sans = bade mote akshar).
# Har post par headline badalta hai taaki same message baar-baar na lage.
# Koi deposit-bonus headline nahi, koi URL nahi, koi fake discount % nahi.
# Headline ke dono taraf premium header emoji (animated) lagta hai;
# text khud Telegram par animate nahi ho sakta, animated hissa premium
# emoji hi hai.
DEFAULT_HEADLINES = [
    "𝗖𝗨𝗣𝗣𝗢𝗡𝗦 𝗦𝗧𝗢𝗥𝗘",
    "𝗦𝗔𝗟𝗘 · 𝗦𝗔𝗟𝗘 · 𝗦𝗔𝗟𝗘",
    "💎 𝗔𝗟𝗟 𝗣𝗥𝗢𝗗𝗨𝗖𝗧𝗦 𝗔𝗧 𝗟𝗢𝗪 𝗣𝗥𝗜𝗖𝗘",
    "⚡ 𝗣𝗥𝗘𝗠𝗜𝗨𝗠 𝗔𝗣𝗣𝗦 — 𝗟𝗢𝗪𝗘𝗦𝗧 𝗣𝗥𝗜𝗖𝗘𝗦",
    "🛍️ 𝗟𝗜𝗩𝗘 𝗦𝗧𝗢𝗖𝗞 · 𝗟𝗜𝗩𝗘 𝗣𝗥𝗜𝗖𝗘𝗦",
    "🎉 𝗕𝗜𝗚 𝗦𝗔𝗟𝗘 𝗜𝗦 𝗟𝗜𝗩𝗘",
    "🚀 𝗜𝗡𝗦𝗧𝗔𝗡𝗧 𝗗𝗘𝗟𝗜𝗩𝗘𝗥𝗬 · 𝟮𝟰/𝟳",
    "🏷️ 𝗣𝗥𝗘𝗠𝗜𝗨𝗠 𝗦𝗨𝗕𝗦𝗖𝗥𝗜𝗣𝗧𝗜𝗢𝗡𝗦 𝗦𝗔𝗟𝗘",
    "⭐ 𝗣𝗥𝗘𝗠𝗜𝗨𝗠 𝗔𝗣𝗣𝗦 𝗔𝗧 𝗦𝗔𝗟𝗘 𝗣𝗥𝗜𝗖𝗘𝗦",
    "💥 𝗦𝗧𝗢𝗖𝗞 𝗟𝗜𝗠𝗜𝗧𝗘𝗗 — 𝗢𝗥𝗗𝗘𝗥 𝗙𝗔𝗦𝗧",
]


def normalise_headlines(raw):
    """Custom headline pool: list ya newline text -> saaf list.

    URL/HTML hata diye jate hain (group URL restrict karta hai), har
    headline max 80 chars, pool max 20, duplicate ek hi baar.
    """
    if isinstance(raw, str):
        lines = raw.splitlines()
    elif isinstance(raw, (list, tuple)):
        lines = [str(x) for x in raw]
    else:
        lines = []
    out = []
    for line in lines:
        text = strip_urls(re.sub(r"<[^>]+>", "", str(line))).strip()[:80]
        if text and text not in out:
            out.append(text)
        if len(out) >= 20:
            break
    return out


def headline_pool(settings):
    """Custom pool set hai to wahi, warna default sale headlines."""
    custom = normalise_headlines((settings or {}).get("headlines"))
    if custom or stock_visible(settings):
        return custom or list(DEFAULT_HEADLINES)
    return [line for line in DEFAULT_HEADLINES if "𝗦𝗧𝗢𝗖𝗞" not in line]


def pick_headline(settings):
    """Agla headline (index persisted hai, preview bhi yahi dikhata hai).

    Pool me 2+ headlines hon to lagataar do post me same headline kabhi
    nahi aayega, kyunki har successful post par index +1 hota hai.
    Headlines OFF hon to None (purana title line chalega).
    """
    settings = settings or {}
    if settings.get("headlines_enabled", True) is False:
        return None
    pool = headline_pool(settings)
    try:
        index = int(settings.get("headline_index") or 0)
    except (TypeError, ValueError):
        index = 0
    return pool[index % len(pool)]


def utf16_len(text):
    return len(str(text).encode("utf-16-le")) // 2


def utf16_slice(text, offset, length):
    raw = str(text).encode("utf-16-le")
    return raw[int(offset) * 2:(int(offset) + int(length)) * 2].decode(
        "utf-16-le", errors="ignore")


def _emoji_entry(raw, default_fallback):
    if isinstance(raw, str) and raw.strip().startswith("{"):
        try:
            raw = json.loads(raw)
        except ValueError:
            return None
    if isinstance(raw, dict):
        doc = raw.get("id", raw.get("document_id"))
        fallback = str(raw.get("fallback") or default_fallback).strip()
    else:
        doc, fallback = raw, default_fallback
    try:
        doc_id = int(doc)
    except (TypeError, ValueError):
        return None
    if doc_id <= 0:
        return None
    return {"id": str(doc_id), "fallback": fallback or default_fallback}


def _as_dict(raw):
    if isinstance(raw, str) and raw.strip():
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    return raw if isinstance(raw, dict) else {}


def normalise_emoji_slots(raw):
    raw = _as_dict(raw)
    out = {}
    for slot, fallback in EMOJI_SLOTS.items():
        entry = _emoji_entry(raw.get(slot), fallback)
        if entry:
            out[slot] = entry
    return out


def normalise_brand_emojis(raw):
    out = {}
    for key, value in _as_dict(raw).items():
        entry = _emoji_entry(value, EMOJI_SLOTS["product"])
        if entry and str(key).strip():
            out[str(key).strip()] = entry
    return out


def extract_custom_emoji(text, entities):
    """First premium emoji in a message -> {"id", "fallback"} or None.

    entities may be Telethon objects or dicts with UTF-16 offset/length.
    """
    for entity in entities or []:
        if isinstance(entity, dict):
            if entity.get("type") not in (None, "custom_emoji",
                                          "MessageEntityCustomEmoji"):
                continue
            offset, length = entity.get("offset"), entity.get("length")
            doc = entity.get("document_id", entity.get("id"))
        else:
            offset = getattr(entity, "offset", None)
            length = getattr(entity, "length", None)
            doc = getattr(entity, "document_id", None)
            if doc is None:
                continue
        try:
            offset, length, doc_id = int(offset), int(length), int(doc)
        except (TypeError, ValueError):
            continue
        if doc_id <= 0 or length <= 0:
            continue
        fallback = utf16_slice(text, offset, length).strip()
        return {"id": str(doc_id), "fallback": fallback or "⭐"}
    return None


class TextBuilder:
    """Builds plain text + entity dicts, tracking UTF-16 offsets."""

    def __init__(self):
        self.parts, self.entities, self.offset = [], [], 0

    def add(self, text, bold=False, italic=False, strike=False,
            custom_emoji_id=None, mention=False):
        text = str(text)
        if not text:
            return self
        length = utf16_len(text)
        if custom_emoji_id:
            self.entities.append({"type": "custom_emoji", "offset": self.offset,
                                  "length": length,
                                  "document_id": int(custom_emoji_id)})
        for kind, flag in (("bold", bold), ("italic", italic),
                           ("strike", strike), ("mention", mention)):
            if flag:
                self.entities.append({"type": kind, "offset": self.offset,
                                      "length": length})
        self.parts.append(text)
        self.offset += length
        return self

    def emoji(self, entry, fallback):
        if entry:
            return self.add(entry.get("fallback") or fallback,
                            custom_emoji_id=entry["id"])
        return self.add(fallback)

    def slot(self, slots, name):
        return self.emoji(slots.get(name), EMOJI_SLOTS[name])

    def build(self):
        return "".join(self.parts), self.entities


def _mention(username, fallback=""):
    name = re.sub(r"[^A-Za-z0-9_]", "", str(username or "").strip().lstrip("@"))
    return f"@{name}" if name else fallback


def footer_parts(mode="bot", bot_username=DEFAULT_BOT_USERNAME,
                 own_username="", custom_text=""):
    """Structured footer. Default: bot username mention, never a URL."""
    mode = str(mode or "bot").lower()
    if mode == "none":
        return None
    if mode == "bio":
        return {"text": "Link in bio — DM to order"}
    if mode == "own":
        mention = _mention(own_username)
        if mention:
            return {"label": "DM to buy:", "mention": mention}
        mode = "bot"
    if mode == "custom":
        text = strip_urls(re.sub(r"<[^>]+>", "", str(custom_text or "")))
        return {"text": text} if text else None
    return {"label": "Buy here:",
            "mention": _mention(bot_username, "@" + DEFAULT_BOT_USERNAME)}


def _render_footer(builder, parts, slots):
    if not parts:
        return
    builder.slot(slots, "footer")
    if parts.get("label"):
        builder.add(" ")
        builder.add(parts["label"], bold=True)
    if parts.get("mention"):
        builder.add(" ")
        builder.add(parts["mention"], bold=True, mention=True)
    elif parts.get("text"):
        builder.add(" ")
        builder.add(parts["text"], bold=True)


def render_list(items, footer=None, emoji_slots=None, brand_emojis=None,
                store_name="Cuppons Store", auto_logos=True, headline=None,
                show_stock=True):
    """One premium list post -> (plain_text, entity_dicts)."""
    if not items:
        raise CatalogError("no selected products to post")
    slots = normalise_emoji_slots(emoji_slots)
    brands = normalise_brand_emojis(brand_emojis)

    categories, order = {}, []
    for item in items:
        category = strip_urls(item.get("category")) or "Other"
        if category not in categories:
            categories[category] = []
            order.append(category)
        categories[category].append(item)

    b = TextBuilder()
    headline = strip_urls(re.sub(r"<[^>]+>", "", str(headline or ""))).strip()
    if headline:
        # BIG rotating sale headline, dono taraf premium header emoji
        # (animated). Neeche store naam wali line har post me rehti hai.
        b.slot(slots, "header")
        b.add(" ")
        b.add(headline, bold=True)
        b.add(" ")
        b.slot(slots, "header")
        b.add("\n")
        b.add(f"{store_name} — Live Prices", bold=True)
    else:
        b.slot(slots, "header")
        b.add(" ")
        b.add(f"{store_name} — Live Prices", bold=True)
    b.add(f"\n{DIVIDER}")
    for index, category in enumerate(order):
        b.add("\n\n" if index else "\n")
        b.slot(slots, "category")
        b.add(" ")
        b.add(category, bold=True)
        for item in categories[category]:
            b.add("\n")
            # Logo automatic hai, manually kuch set nahi karna padta:
            # manual brand override > store catalog ka animated logo
            # (brand_emoji_id) > brand keyword icon > category icon.
            brand = brands.get(item["key"])
            auto_icon, _source = brand_icon_for(item)
            if brand:
                b.emoji(brand, EMOJI_SLOTS["product"])
            elif auto_logos and item.get("brand_emoji_id"):
                # Fallback wahi auto brand icon hai, taaki Premium na
                # ho tab bhi line par sahi brand icon dikhe.
                b.emoji({"id": str(item["brand_emoji_id"]),
                         "fallback": item.get("brand_fallback") or auto_icon}, auto_icon)
            elif auto_logos:
                b.add(auto_icon)
            else:
                b.slot(slots, "product")
            name = strip_urls(item["name"]) or item["key"]
            sold_out = int(item.get("stock") or 0) <= 0
            b.add(" ")
            b.add(name, bold=not sold_out, strike=sold_out)
            b.add(" — ")
            b.slot(slots, "price")
            b.add(" ")
            b.add(f"{format_price(item['usd'])} USDT", bold=True)
            if not show_stock and not sold_out:
                continue
            b.add(" · ")
            if sold_out:
                b.slot(slots, "sold_out")
                b.add(" ")
                b.add("Sold out", bold=True)
            elif int(item["stock"]) <= LOW_STOCK_AT:
                b.slot(slots, "low_stock")
                b.add(f" {stock_label(item['stock'])}")
            else:
                b.slot(slots, "stock")
                b.add(f" {stock_label(item['stock'])}")
    b.add(f"\n{DIVIDER}")
    if footer:
        b.add("\n")
        _render_footer(b, footer, slots)
    b.add("\n")
    b.add("Prices update live · stock limited — order before it sells out!"
          if show_stock else "Prices update live", italic=True)
    return b.build()
