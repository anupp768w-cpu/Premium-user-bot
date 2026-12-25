"""One Telegram price list in selection order, with UTF-16 formatting entities.

The payment row uses the synced Binance Pay and UPI marks or plain emoji.

Premium (custom) emojis: each slot / brand emoji stores a document_id plus
the unicode fallback character that was in Anup's message. Rendering puts
the fallback character in the text and a custom_emoji entity over it, so
Premium accounts see the premium emoji and everyone else (or an unset
slot) sees a clean unicode emoji. Entity offsets/lengths are UTF-16 code
units, as Telegram requires.
"""

import json
import re
import unicodedata

from logos import PAYMENTS, reseller_mode, show_prices as prices_visible, show_stock as stock_visible
from design import Design
from wording import message_pool
from autoemoji import brand_icon_for
from catalog import LOW_STOCK_AT, CatalogError, price_parts, strip_urls

DEFAULT_BOT_USERNAME = "TheCupponsStoreBot"
DIVIDER = "──────────────────"
RULES = {"original": DIVIDER, "signature": "━━━━━  ◇  ━━━━━",
         "studio": "", "edition": "━━━━━━━━━━━━━━",
         "press": "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄", "clean": "",
         "bloom": "˚  ·  ✿  ·  ˚", "ticket": "✂︎ ┄ ┄ ┄ ┄ ┄ ┄ ┄ ┄", "mono": ""}
FOOTER_MODES = ("bot", "own", "bio", "custom", "none")

EMOJI_SLOTS = {
    "header": "🔥",
    "product": "🛍️",
    "stock": "✅",
    "low_stock": "⚠️",
    "sold_out": "❌",
    "footer": "🛒",
    **PAYMENTS,
}

# Rotating BIG sale headlines (unicode bold sans = bade mote akshar).
# Har post par headline badalta hai taaki same message baar-baar na lage.
# Koi deposit-bonus headline nahi, koi URL nahi, koi fake discount % nahi.
# Headline ke dono taraf premium header emoji (animated) lagta hai;
# text khud Telegram par animate nahi ho sakta, animated hissa premium
# emoji hi hai.
DEFAULT_HEADLINES = [
    "𝗖𝗨𝗣𝗣𝗢𝗡𝗦 𝗦𝗧𝗢𝗥𝗘",
    "𝗣𝗥𝗘𝗠𝗜𝗨𝗠 𝗣𝗜𝗖𝗞𝗦",
    "𝗧𝗢𝗗𝗔𝗬’𝗦 𝗣𝗥𝗜𝗖𝗘𝗦",
    "𝗦𝗧𝗢𝗥𝗘 𝗦𝗘𝗟𝗘𝗖𝗧𝗜𝗢𝗡",
    "𝗟𝗜𝗩𝗘 𝗦𝗧𝗢𝗖𝗞",
    "𝗣𝗥𝗘𝗠𝗜𝗨𝗠 𝗔𝗣𝗣𝗦",
    "𝗗𝗔𝗜𝗟𝗬 𝗣𝗜𝗖𝗞𝗦",
    "𝗦𝗨𝗕𝗦𝗖𝗥𝗜𝗣𝗧𝗜𝗢𝗡𝗦",
    "𝗢𝗡 𝗦𝗔𝗟𝗘",
    "𝗟𝗜𝗩𝗘 𝗣𝗥𝗜𝗖𝗘𝗦",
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


_MONEY = re.compile(
    r"(?:[$₹€£]|\b(?:USDT|USD|INR|Rs\.?))\s*\d[\d,.]*"
    r"|\d[\d,.]*\s*(?:USDT\b|USD\b|INR\b|Rs\b|[$₹€£])", re.I)


def contains_amount(text):
    return bool(_MONEY.search(unicodedata.normalize("NFKC", text)))


def catalog_name(text):
    """Remove explicit currency amounts without stripping plan lengths or editions."""
    if not contains_amount(text):
        return text
    return _MONEY.sub("", unicodedata.normalize("NFKC", text)).strip(" •·|/—–-()")


def headline_pool(settings):
    """Keep owner headlines ahead of message titles and the original list rotation."""
    custom = normalise_headlines((settings or {}).get("headlines"))
    prices = prices_visible(settings)
    if not prices or reseller_mode(settings):
        custom = [line for line in custom if not contains_amount(line)]
    if custom:
        return custom
    messages = message_pool(Design.current(settings), prices=prices)
    if messages:
        return [message.title for message in messages]
    return [line for line in DEFAULT_HEADLINES
            if (stock_visible(settings) or "𝗦𝗧𝗢𝗖𝗞" not in line)
            and (prices or "𝗣𝗥𝗜𝗖𝗘𝗦" not in line)]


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
            custom_emoji_id=None, mention=False, code=False):
        text = str(text)
        if not text:
            return self
        length = utf16_len(text)
        if custom_emoji_id:
            self.entities.append({"type": "custom_emoji", "offset": self.offset,
                                  "length": length,
                                  "document_id": int(custom_emoji_id)})
        for kind, flag in (("bold", bold), ("italic", italic),
                           ("strike", strike), ("mention", mention), ("code", code)):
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

    def quote_from(self, start, first_entity):
        # Telegram expects the outer entity before all nested formatting.
        self.entities.insert(first_entity, {"type": "blockquote", "offset": start,
                                            "length": self.offset - start})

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
            return {"label": "DM to order", "mention": mention}
        mode = "bot"
    if mode == "custom":
        text = strip_urls(re.sub(r"<[^>]+>", "", str(custom_text or "")))
        return {"text": text} if text else None
    return {"label": "Order via",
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


def _header(b, slots, headline, store_name, style, count, show_prices):
    fallback = f"{store_name} — Live Prices" if show_prices else store_name
    label = "Price list" if show_prices else "Catalog"
    if style != "original":
        # Use Telegram's native bold for the alternate mastheads. Preserve custom wording.
        title = (unicodedata.normalize("NFKC", headline)
                 if headline in DEFAULT_HEADLINES else headline)
        title = title or fallback
        subtitle = headline and title.casefold() != store_name.casefold()
        if style == "bloom":
            b.add("❀  ").add(title, bold=True).add("  ❀")
            if subtitle:
                b.add("\n").add(store_name, italic=True)
        elif style == "ticket":
            b.add("╭  ").add(store_name.upper(), bold=True)
            b.add("   ").add(f"{count:02d} ITEM" + ("S" if count != 1 else ""), italic=True)
            b.add("\n╰  ").add(title if subtitle else label, italic=True)
        elif style == "mono":
            b.add("■  ").add(store_name.upper(), bold=True)
            b.add("\n└  ").add(title if subtitle else label)
        elif style == "studio":
            b.add(title, bold=True).add("\n")
            if subtitle:
                b.add(store_name).add("  ·  ")
            b.add(f"{count} product" + ("s" if count != 1 else ""), italic=True)
            b.quote_from(0, 0)
        elif style == "edition":
            b.add(label.upper() + "   /   ", italic=True).add(f"{count:02d} ITEMS" if count != 1 else "01 ITEM")
            b.add("\n").add(title, bold=True)
            if subtitle:
                b.add("  ·  ").add(store_name, italic=True)
        elif style == "signature":
            b.add("✦  ").add(title, bold=True)
            if subtitle:
                b.add("\n").add(store_name, italic=True)
        elif style == "press":
            b.add(store_name.upper() if subtitle else title, bold=True)
            b.add("\n").add(title if subtitle else label, italic=True)
        else:
            b.add(title, bold=True)
            if subtitle:
                b.add("  /  ").add(store_name, italic=True)
        return
    if headline:
        b.slot(slots, "header")
        b.add(" ")
        b.add(headline, bold=True)
        b.add(" ")
        b.slot(slots, "header")
        if headline != DEFAULT_HEADLINES[0] or store_name != "Cuppons Store":
            b.add("\n")
            b.add(store_name, italic=True)
    else:
        b.slot(slots, "header")
        b.add(" ")
        b.add(fallback, bold=True)


def _logo(b, item, slots, brands, auto_logos):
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


def _stock(b, item, slots, sold_out, *, stacked=False):
    b.add("\n    " if stacked else " · ")
    if sold_out:
        b.slot(slots, "sold_out")
        b.add(" ")
        b.add("Sold out", bold=True)
    elif int(item["stock"]) <= LOW_STOCK_AT:
        b.slot(slots, "low_stock")
        b.add(f" {item['stock']} left")
    else:
        b.slot(slots, "stock")
        b.add(f" {item['stock']} in stock")


def render_list(items, footer=None, emoji_slots=None, brand_emojis=None,
                store_name="Cuppons Store", auto_logos=True, headline=None,
                show_stock=True, layout="spaced", names=None,
                template="classic", style="original", intro="",
                show_prices=True, show_payments=True, reseller=False, usdt=True):
    """One premium list post -> (plain_text, entity_dicts)."""
    if not items:
        raise CatalogError("no selected products to post")
    slots = normalise_emoji_slots(emoji_slots)
    brands = normalise_brand_emojis(brand_emojis)
    b = TextBuilder()
    headline = strip_urls(re.sub(r"<[^>]+>", "", str(headline or ""))).strip()
    _header(b, slots, headline, store_name, style, len(items), show_prices)
    if reseller:
        b.add("\n🤝 ").add("Sell for Resellers", bold=True)
    rule = "\n" + RULES.get(style, DIVIDER)
    b.add(rule).add("\n")
    if intro:
        b.add(intro).add("\n\n")
    list_start, list_entity = b.offset, len(b.entities)
    featured = next((i for i, row in enumerate(items) if int(row.get("stock") or 0) > 0), None)
    for index, item in enumerate(items):
        if index:
            if layout == "compact":
                b.add("\n")
            else:
                b.add("\n│\n" if template == "outline" else "\n\n")
        start, first_entity = b.offset, len(b.entities)
        spotlight = template == "spotlight" and index == featured
        card = template == "cards" or spotlight
        sold_out = int(item.get("stock") or 0) <= 0
        name = strip_urls((names or {}).get(item["key"])) or strip_urls(item["name"]) or item["key"]
        if show_prices:
            prefix, amount, suffix = price_parts(item["usd"], usdt=usdt)
            price = prefix + amount + suffix
        if spotlight:
            b.add("FEATURED", italic=True).add("\n")
        elif template == "numbered":
            b.add(f"{index + 1:02d}", bold=True).add("   ")
        elif template == "price" and show_prices:
            b.add(price, bold=True).add("\n" if layout == "stacked" else "   /   ")
        elif template == "outline":
            branch = "└" if index == len(items) - 1 else ("┌" if not index else "├")
            b.add(branch + "─  ")
        _logo(b, item, slots, brands, auto_logos)
        b.add(" ").add(name, bold=card or template in ("mini", "ledger"),
                       italic=template == "collection", strike=show_stock and sold_out)
        if show_prices and template != "price":
            separator = {"mini": "  ·  ", "ledger": "   /   ", "outline": "  ·  ",
                         "collection": "   →   "}.get(template, " — ")
            if layout == "stacked" or spotlight:
                separator = "\n\u2003  "
                if template == "outline":
                    separator = "\n│       " if index < len(items) - 1 else "\n\u2003     "
            b.add(separator)
            if template == "ledger":
                b.add(prefix).add(amount, code=True).add(suffix)
            else:
                b.add(price, bold=template != "mini", italic=template == "mini")
        if show_stock:
            _stock(b, item, slots, sold_out, stacked=not show_prices and layout == "stacked")
        if card:
            b.quote_from(start, first_entity)
    if template == "collection":
        b.quote_from(list_start, list_entity)
    if not show_payments and not footer:
        return b.build()
    b.add(rule)
    if style == "edition" and footer:
        b.add("\n")
        _render_footer(b, footer, slots)
    if show_payments:
        b.add("\nPay via  " if style == "original" else "\n")
        b.slot(slots, "binance")
        b.add(" Binance Pay", bold=True)
        b.add("  ·  ")
        b.slot(slots, "upi")
        b.add(" UPI", bold=True)
    if footer and style != "edition":
        b.add("\n")
        _render_footer(b, footer, slots)
    return b.build()
