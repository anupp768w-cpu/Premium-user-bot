"""Live store catalog: parsing, selection flags, price formatting.

Pure functions only - no Telegram, network or env access - so everything
here is unit-testable with a mock catalog.

Catalog JSON (store website public endpoint):
    {"ok": true, "products": [{"key", "name", "category", "desc",
                               "usd", "stock", ...}, ...]}
Retail uses the website's usd field. Reseller mode uses only the final
price_usd from the authenticated products endpoint, with stock from that feed.
"""

import re
from decimal import Decimal, InvalidOperation

LOW_STOCK_AT = 5
_URL_RE = re.compile(r"(?:https?://|www\.|t\.me/)\S+", re.IGNORECASE)


class CatalogError(RuntimeError):
    """Catalog unusable this cycle: skip the post, never show stale prices."""


def strip_urls(text):
    """Group URLs restrict karta hai - name/desc se URL hatao, ek line rakho."""
    return " ".join(_URL_RE.sub("", str(text or "")).split())


def parse_catalog(data, *, reseller=False):
    if not isinstance(data, dict) or data.get("ok") is not True:
        raise CatalogError("catalog response ok != true")
    raw_products = data.get("products")
    if not isinstance(raw_products, list):
        raise CatalogError("catalog response has no products list")
    products = []
    for raw in raw_products:
        if not isinstance(raw, dict):
            continue
        key = str(raw.get("key") or "").strip()
        if not key:
            continue
        try:
            price = Decimal(str(raw.get("price_usd" if reseller else "usd")))
            if not price.is_finite() or price < 0:
                continue
        except (InvalidOperation, ValueError):
            continue
        try:
            stock = int(raw.get("stock") or 0)
        except (TypeError, ValueError):
            stock = 0
        # Store catalog animated brand logo bhej sakta hai (STORE-PATCH.md
        # ke baad brand_emoji_id; supplier fields bhi accept hote hain).
        # Sirf asli bade document_id - junk value logo nahi banegi.
        brand_emoji_id = ""
        for field in ("brand_emoji_id", "custom_emoji_id", "emoji_id",
                      "icon_emoji_id"):
            value = str(raw.get(field) or "").strip()
            if value.isdigit() and len(value) > 8:
                brand_emoji_id = value
                break
        products.append({
            "key": key,
            "name": strip_urls(raw.get("name") or key) or key,
            "category": strip_urls(raw.get("category") or "Other") or "Other",
            "desc": strip_urls(raw.get("desc") or ""),
            "usd": price,
            "reseller": reseller,
            "stock": max(stock, 0),
            "brand": str(raw.get("brand") or "").strip(),
            "brand_emoji_id": brand_emoji_id,
        })
    if not products:
        raise CatalogError("catalog is empty")
    return products


def format_price(value, *, compact=False):
    """Keep every significant decimal digit without rounding the source price."""
    price = Decimal(str(value))
    whole, _, fraction = format(price, "f").partition(".") if price else ("0", "", "")
    fraction = fraction.rstrip("0")
    if not compact:
        fraction = fraction.ljust(2, "0")
    return f"{whole}.{fraction}" if fraction else whole


def price_parts(value, *, usdt=True):
    """Separate the currency so the ledger can style just the number."""
    if usdt:
        return "", format_price(value), " USDT"
    return "$ ", format_price(value, compact=True), ""


def price_label(value, *, usdt=True):
    return "".join(price_parts(value, usdt=usdt))


def stock_label(stock):
    stock = int(stock or 0)
    if stock <= 0:
        return "Sold out"
    if stock <= LOW_STOCK_AT:
        return f"Low stock · only {stock} left"
    return f"{stock} in stock"


# Selection stored in Supabase as jsonb:
#   [{"key": "chatgpt_plus", "always": false},
#    {"key": "spotify_3m", "always": true}]
# The saved "always" flags only apply in the optional per-product mode.

def normalise_selection(raw):
    """Any stored shape -> ordered [{"key", "always"}] without duplicates."""
    entries = []
    if isinstance(raw, str):
        parts = [p for p in re.split(r"[,\s]+", raw) if p]
        raw = [{"key": p[:-7], "always": True} if p.lower().endswith(":always")
               else {"key": p, "always": False} for p in parts]
    if not isinstance(raw, (list, tuple)):
        return entries
    seen = set()
    for entry in raw:
        if isinstance(entry, dict):
            key = str(entry.get("key") or "").strip()
            always = bool(entry.get("always"))
        elif isinstance(entry, (list, tuple)) and len(entry) == 2:
            key, always = str(entry[0]).strip(), bool(entry[1])
        else:
            key, always = str(entry).strip(), False
        if key and key not in seen:
            seen.add(key)
            entries.append({"key": key, "always": always})
    return entries


def select_products(products, selection, *, include_sold_out=True):
    """Keep all selected variants in order unless per-product filtering is enabled.

    Returns (items, missing_keys, hidden_sold_out_keys).
    """
    by_key = {p["key"]: p for p in products}
    items, missing, hidden = [], [], []
    for entry in normalise_selection(selection):
        product = by_key.get(entry["key"])
        if product is None:
            missing.append(entry["key"])
        elif not include_sold_out and product["stock"] <= 0 and not entry["always"]:
            hidden.append(entry["key"])
        else:
            items.append(product)
    return items, missing, hidden


def toggle_selection(selection, key):
    """Panel tap: selected hai to hatao, nahi hai to end me add karo."""
    entries = normalise_selection(selection)
    if any(e["key"] == key for e in entries):
        return [e for e in entries if e["key"] != key], False
    entries.append({"key": key, "always": False})
    return entries, True


def toggle_always(selection, key):
    entries = normalise_selection(selection)
    out, found = [], None
    for entry in entries:
        if entry["key"] == key:
            entry = {"key": key, "always": not entry["always"]}
            found = entry["always"]
        out.append(entry)
    return out, found
