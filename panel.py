"""Inline-button control panel logic (pure, mock-testable).

A Telegram *user* account cannot send inline keyboards - not even in
Saved Messages. So the panel lives in a companion BotFather bot
(bot.py wires it); this module only builds screens and computes
settings transitions. Buttons are (label, callback_data) pairs;
callback_data stays well under Telegram's 64-byte limit by mapping
product keys through short hashes kept in PanelState.key_map.
"""

import hashlib
import math
import re
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone

from catalog import normalise_selection, price_label, stock_label, strip_urls, toggle_always, toggle_selection
from autoemoji import SLOT_MATCH
from design import Design, STYLES, TEMPLATES, WORDING
from logos import (BRANDS, PAYMENTS, LAYOUTS, display_names, display_slots, include_sold_out,
                   layout_mode, reseller_mode,
                   show_payments, show_prices, show_stock, show_usdt)
from core import (MIN_INTERVAL, cleared_safety, legacy_flood_wait, post_delay,
                  recovery_interval, safety_status)
from render import (
    EMOJI_SLOTS, FOOTER_MODES, headline_pool, normalise_brand_emojis,
    normalise_emoji_slots, normalise_headlines, pick_headline,
)

IST = timezone(timedelta(hours=5, minutes=30))

PAGE_SIZE = 8
INTERVAL_PRESETS = (30, 60, 120, 300)


def is_admin(user_id, admin_id):
    try:
        return int(user_id) == int(admin_id) and int(admin_id) > 0
    except (TypeError, ValueError):
        return False


@dataclass
class Screen:
    text: str
    buttons: list = field(default_factory=list)  # rows of (label, data)


@dataclass
class PanelState:
    """Per-admin panel session (memory only; settings live in Supabase)."""
    key_map: dict = field(default_factory=dict)   # hash -> product key
    prompt: str = ""                              # pending text prompt kind
    catalog: list = field(default_factory=list)   # last fetched products

    def key_token(self, key):
        token = hashlib.sha1(key.encode()).hexdigest()[:10]
        self.key_map[token] = key
        return token

    def resolve(self, token):
        return self.key_map.get(token)


def _back():
    return [("⬅️ Back", "home")]


def flood_active(settings, now=None):
    paused, reason, _, manual = safety_status(settings, now)
    return paused and not manual and reason.startswith("FloodWait")


def safety_line(settings, now=None):
    """Safety pause ki ek line, ya '' jab pause nahi hai."""
    paused, reason, paused_until, manual = safety_status(settings, now)
    if not paused:
        return ""
    if manual:
        return f"🛑 Safety pause: {reason} — tap Resume to continue"
    now = time.time() if now is None else now
    remaining = max(math.ceil(paused_until - now), 0)
    until = datetime.fromtimestamp(paused_until, IST).strftime("%d %b %H:%M:%S")
    hours, remainder = divmod(remaining, 3600)
    minutes, seconds = divmod(remainder, 60)
    after = "automatic posting will resume" if settings.get("enabled") else "automatic posting is off"
    if legacy_flood_wait(settings, now):
        after = "🚀 Post Now is available for one check."
    return (f"⏳ {reason} — until {until} IST "
            f"({hours:02}:{minutes:02}:{seconds:02} left), {after}")


def home_screen(settings, status_line="", now=None):
    enabled = bool(settings.get("enabled"))
    selected = normalise_selection(settings.get("selected"))
    safety = safety_line(settings, now)
    reseller = reseller_mode(settings)
    usdt = show_usdt(settings)
    headlines_on = settings.get("headlines_enabled", True) is not False
    text = (
        "🎛️ Cuppons Store — Userbot Control\n"
        f"Status: {'▶️ ON' if enabled else '⏹ OFF'} · "
        f"every {settings.get('interval_seconds', 30)} sec\n"
        f"Group: {settings.get('group_target') or '(not set)'}\n"
        f"🎨 {Design.current(settings).label}\n"
        f"Selected: {len(selected)} products · "
        f"Footer: {settings.get('footer_mode') or 'bot'} "
        f"(@{settings.get('bot_username') or 'TheCupponsStoreBot'})"
        + (f"\n{safety}" if safety else "")
        + (f"\n{status_line}" if status_line else "")
    )
    buttons = [
        [("⏹ Turn off" if enabled else "▶️ Turn on", "toggle_on"),
         ("🚀 Post now", "post_now")],
        [("⭐ Stars group · Manual only", "stars:menu")],
        [("👁 Preview", "preview"), ("🧪 Send Test", "send_test")],
        [("✍️ Message text", "words"), ("🎨 Templates & styles", "design")],
        [(f"💰 Prices: {'ON' if show_prices(settings) else 'OFF'}", "toggle_prices"),
         (f"💳 Payments: {'ON' if show_payments(settings) else 'OFF'}", "toggle_payments")],
        [(f"💵 USDT: {'ON' if usdt else 'OFF'} · {price_label('1.90', usdt=usdt)}", "toggle_usdt")],
        [(f"🤝 Sell for Resellers: {'ON' if reseller else 'OFF'}",
          "reseller_off" if reseller else "reseller_preview")],
        [("🎨 Layout", "layout"), ("🟣 MUSE AI logo", "muse")],
        [("🛍 Select products", "products:0"), ("📌 Selected", "selected:0")],
        [(f"📦 Show stock: {'ON' if show_stock(settings) else 'OFF'}", "toggle_stock"),
         ("🏷 Product logos", "logo_setup")],
        [("⏱ Interval", "interval"), ("📊 Status", "status")],
        [("👥 Group", "group"), ("📝 Footer", "footer")],
        [("⭐ Premium emojis", "emojis"),
         (f"🔥 Headlines: {'ON' if headlines_on else 'OFF'}", "headlines")],
        [(f"🗑 Delete previous: {'ON' if settings.get('delete_previous', True) else 'OFF'}",
          "toggle_delete"),
         (f"✏️ Edit instead: {'ON' if settings.get('edit_instead') else 'OFF'}",
          "toggle_edit")],
    ]
    if safety and not flood_active(settings, now):
        buttons.insert(0, [("▶️ Resume posting",
                            "resume_safety")])
    return Screen(text, buttons)


def headlines_screen(settings):
    on = settings.get("headlines_enabled", True) is not False
    custom = normalise_headlines(settings.get("headlines"))
    pool = headline_pool(settings)
    next_headline = pick_headline(settings) or "(headlines off)"
    text = (
        "🔥 Headlines\n"
        f"Status: {'ON' if on else 'OFF'} · pool: {len(pool)} headlines "
        f"({'custom' if custom else 'built-in'})\n"
        f"Next title: {next_headline}\n"
        "Custom headlines take priority over message titles. "
        "Select Message text → Rotate to change the body after each regular post."
    )
    if custom:
        text += "\n\nYour headlines:\n" + "\n".join(
            f"{i + 1}. {h}" for i, h in enumerate(custom))
    rows = [
        [(f"🔥 Headlines: {'ON' if on else 'OFF'} (tap = toggle)",
          "toggle_headlines")],
        [("✍️ Custom headlines", "prompt:headlines")],
        [("🔄 Default headlines", "headlines_reset")],
        _back(),
    ]
    return Screen(text, rows)


def interval_screen(settings):
    current = settings.get("interval_seconds", 30)
    rows = [[(f"{'✅ ' if current == sec else ''}{sec} sec", f"interval:{sec}")
             for sec in INTERVAL_PRESETS[:2]],
            [(f"{'✅ ' if current == sec else ''}{sec // 60} min", f"interval:{sec}")
             for sec in INTERVAL_PRESETS[2:]],
            [("✍️ Custom seconds", "prompt:interval")],
            _back()]
    return Screen(f"⏱ Interval: har {current} sec me ek list post\n"
                  "30 sec par FloodWait ka risk hai. Lambe send wait ke baad "
                  "pehli successful post par interval badhega (5–30 min).", rows)


def group_screen(settings):
    return Screen(
        f"👥 Promotion group: {settings.get('group_target') or '(not set)'}\n"
        "Auto-post ke liye free group. Paid group ke liye ⭐ Stars group kholo.",
        [[("✍️ Group set karo", "prompt:group")],
         [("🗑 Group hatao", "group_clear")],
         _back()])


def footer_screen(settings):
    mode = settings.get("footer_mode") or "bot"
    labels = {"bot": "🤖 Bot username", "own": "👤 Mera username",
              "bio": "🔗 Link in bio", "custom": "✍️ Custom text",
              "none": "🚫 Footer nahi"}
    rows = [[(f"{'✅ ' if mode == m else ''}{labels[m]}", f"footer:{m}")]
            for m in FOOTER_MODES]
    rows += [[("Bot username set", "prompt:bot_username"),
              ("Mera username set", "prompt:own_username")],
             [("Custom footer text set", "prompt:footer_text")],
             _back()]
    return Screen(
        "📝 Footer (group me URL nahi jata)\n"
        f"Mode: {mode} · Bot: @{settings.get('bot_username') or 'TheCupponsStoreBot'}"
        f" · Mera: @{settings.get('own_username') or '(set nahi)'}"
        f"\nCustom: {settings.get('footer_text') or '(khaali)'}", rows)


def products_screen(products, settings, state, page=0):
    """Live catalog, tap = select/unselect. Sorted in-stock first."""
    selected = {e["key"]: e["always"]
                for e in normalise_selection(settings.get("selected"))}
    rows_sorted = sorted(products, key=lambda p: (
        p["stock"] <= 0, p["category"].lower(), p["name"].lower()))
    pages = max(1, (len(rows_sorted) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(page, 0), pages - 1)
    buttons = []
    usdt = show_usdt(settings)
    for p in rows_sorted[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]:
        mark = "✅" if p["key"] in selected else "⬜"
        label = (f"{mark} {p['name'][:34]} — {price_label(p['usd'], usdt=usdt)}"
                 f" · {stock_label(p['stock'])}")
        buttons.append([(label, f"toggle:{state.key_token(p['key'])}:{page}")])
    nav = []
    if page > 0:
        nav.append(("⬅️ Prev", f"products:{page - 1}"))
    nav.append((f"{page + 1}/{pages}", "noop"))
    if page < pages - 1:
        nav.append(("Next ➡️", f"products:{page + 1}"))
    buttons += [nav, [("📌 Selected dekho", "selected:0")], _back()]
    return Screen(
        f"🛍 Select products · {'Reseller API' if reseller_mode(settings) else 'Retail'}\n"
        f"Selected: {len(selected)} · live prices and stock", buttons)


def selected_screen(settings, state, page=0, catalog_by_key=None):
    entries = normalise_selection(settings.get("selected"))
    if not entries:
        return Screen("📌 Koi product select nahi hai.\n"
                      "Products screen se tap karke select karo.",
                      [[("🛍 Products", "products:0")], _back()])
    pages = max(1, (len(entries) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(page, 0), pages - 1)
    usdt = show_usdt(settings)
    show_all = include_sold_out(settings)
    buttons = [[("✅ Show all" if show_all else "Show all", f"soldout:all:{page}"),
                ("Per item" if show_all else "✅ Per item", f"soldout:item:{page}")]]
    for entry in entries[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]:
        key = entry["key"]
        product = (catalog_by_key or {}).get(key)
        name = (display_names(settings).get(key) or (product["name"] if product else key))[:30]
        live = (f"{stock_label(product['stock'])} · {price_label(product['usd'], usdt=usdt)}"
                if product else "Missing from feed" if catalog_by_key is not None else "Feed offline")
        token = state.key_token(key)
        buttons.append([(f"✏️ {name} — {live}", f"edititem:{token}")])
        actions = [("❌ Remove", f"toggle:{token}:{page}:selected")]
        if not show_all:
            actions.insert(0, (f"{'✅' if entry['always'] else '⬜'} Show if sold out",
                               f"always:{token}:{page}"))
        buttons.append(actions)
    nav = []
    if page > 0:
        nav.append(("⬅️ Prev", f"selected:{page - 1}"))
    nav.append((f"{page + 1}/{pages}", "noop"))
    if page < pages - 1:
        nav.append(("Next ➡️", f"selected:{page + 1}"))
    buttons += [nav, _back()]
    hint = ("Every selected item in the feed stays listed, including sold-out items."
            if show_all else "Check Show if sold out to keep an item listed at zero stock.")
    return Screen(
        f"📌 {'Reseller API' if reseller_mode(settings) else 'Retail'} · {len(entries)} selected\n"
        f"{hint}\nTap a name to rename or reorder.", buttons)


def design_buttons(draft, active, valid=True, words=False):
    """Carry both copy and layout in the private preview until explicitly applied."""
    target = "words:" if words else "design:"

    def choices(field, options):
        buttons = []
        for key, label in options.items():
            choice = replace(draft, **{field: key})
            if field == "template" and not draft.rotates:
                choice = replace(choice, wording="match")
            buttons.append((("✓ " if key == getattr(draft, field) else "") + label,
                            target + choice.code))
        return buttons

    if words:
        options = choices("wording", WORDING)
        rows = [options[i:i + 3] for i in range(0, len(options), 3)]
        rows.append([("🎨 Templates & styles", "design:" + draft.code)])
    else:
        rows = [[("✍️ Message text · " + WORDING[draft.wording], "words:" + draft.code)]]
        for field, options in (("template", TEMPLATES), ("style", STYLES)):
            buttons = choices(field, options)
            rows.extend(buttons[i:i + 3] for i in range(0, len(buttons), 3))
        rows.append(choices("layout", LAYOUTS))
    if valid and draft != active:
        rows.append([("✅ Apply message" if words else "✅ Apply design", "apply_design:" + draft.code),
                     ("↩ Saved", target + active.code)])
    elif not valid:
        rows.append([("🛍 Products", "products:0"), ("🔄 Retry", target + draft.code)])
    rows.append([("⬅️ Panel", "home"), ("Classic reset", "design:" + Design(wording="plain").code)])
    return rows


def layout_screen(settings):
    current = layout_mode(settings)
    modes = [(("✓ " if key == current else "") + label, f"layout:{key}")
             for key, label in LAYOUTS.items()]
    return Screen(
        "🎨 List layout\n"
        "Spaced · separate products with a blank line\n"
        "Compact · one product per line\n"
        "Two lines · show enabled details below each name\n\n"
        "Tap a product in Selected to rename or reorder it.",
        [modes, [("📌 Selected", "selected:0"), ("👁 Preview", "layout_preview")], _back()])


def muse_screen(settings):
    custom = display_slots(settings).get("_muse_logo")
    return Screen(
        "🟣 MUSE AI logo\n"
        + ("Aapka custom logo active hai." if custom else "Default logo active hai.")
        + "\nSabhi MUSE AI plans par lagega. Kisi product ka alag manual logo ho "
          "toh wahi dikhega.\n\n"
          "Telegram custom emoji directly set kar sakte ho. PNG/JPG se "
          "naya public emoji pack sirf confirmation ke baad banega. "
          "Reset se pehle banaya hua pack delete nahi hoga.",
        [[("⭐ Telegram custom emoji", "prompt:muse_emoji")],
         [("🖼 PNG / JPG upload", "prompt:muse_image")],
         [("↩ Default logo", "muse_reset"), ("👁 Preview", "muse_preview")],
         _back()])


def item_screen(settings, state, key):
    items = normalise_selection(settings.get("selected"))
    pos = next((i for i, entry in enumerate(items) if entry["key"] == key), None)
    if pos is None:
        return Screen("Product select karo.", [[("📌 Selected", "selected:0")]])
    name = next((p["name"] for p in state.catalog if p["key"] == key), key)
    alias = display_names(settings).get(key, name)
    token = state.key_token(key)
    moves = []
    if pos:
        moves.extend([("⏫ Top", f"move:top:{token}"), ("⬆ Up", f"move:up:{token}")])
    if pos < len(items) - 1:
        moves.append(("⬇ Down", f"move:down:{token}"))
    rows = [moves] if moves else []
    rows += [[("✏️ Short name", f"prompt:alias:{token}"), ("↩ Original", f"unalias:{token}")],
             [("🏷 Product logo", f"brand:{token}"), ("👁 Preview", f"item_preview:{token}")],
             [("⬅️ Selected", f"selected:{pos // PAGE_SIZE}")]]
    return Screen(f"📌 {pos + 1}/{len(items)} · {name}\nPost mein naam • {alias}\n"
                  "Price and stock visibility follow your panel settings.", rows)


def logo_setup_screen(settings):
    pack = display_slots(settings).get("_brand_pack") or {}
    if not isinstance(pack, dict):
        pack = {}
    capcut = "✅" if "capcut" in pack else "Sync pending"
    hma = "✅" if "hma" in pack else "Sync pending"
    count = len(BRANDS.keys() & pack.keys())
    paid = len(PAYMENTS.keys() & pack.keys())
    return Screen(
        f"🏷 Product logos · {count}/{len(BRANDS)} saved\n"
        f"Payment logos · {paid}/2 saved\n"
        f"CapCut · {capcut}  |  HMA VPN · {hma}\n\n"
        "Confirm karne par public Telegram emoji pack banega. "
        "Pehle se pack hai toh missing product aur payment logos usi mein judenge. "
        "Pack aapke Telegram account ka hoga aur link se share ho sakta hai. "
        "Sirf wahi logos use karein jinki permission hai.\n\n"
        "MUSE AI ke liye M icon hai. Manual overrides pehle rahenge. "
        "Baaki products par normal emoji dikhega. Group mein test post nahi jayega.",
        [[("🟣 MUSE AI logo", "muse")],
         [("✅ Create / sync public pack", "create_logos")],
         [("🟡 Binance Pay", "emoji_slot:binance"), ("📲 UPI", "emoji_slot:upi")],
         [("✍️ Set one product manually", "brand_list")], _back()])


def emojis_screen(settings):
    slots = normalise_emoji_slots(settings.get("emoji_slots"))
    auto = normalise_emoji_slots(settings.get("auto_emoji_slots"))
    brands = normalise_brand_emojis(settings.get("brand_emojis"))
    auto_logos = settings.get("auto_logos", True) is not False
    rows = [[("🔄 Auto Premium Emojis (packs se refresh)", "auto_emojis")],
            [(f"🏷 Auto Logos: {'ON' if auto_logos else 'OFF'}",
              "toggle_auto_logos")]]
    rows += [[(f"{'⭐' if slot in slots else '🤖' if slot in auto else '⬜'}"
               f" {slot} {fallback}", f"emoji_slot:{slot}")]
             for slot, fallback in EMOJI_SLOTS.items()]
    rows += [[("🏷 Product logos", "logo_setup")],
             [(f"🏷 Brand emoji per product ({len(brands)} manual set)",
               "brand_list")],
             _back()]
    return Screen(
        "⭐ Premium emojis + automatic product icons\n"
        f"Auto slots: {len(auto)}/{len(SLOT_MATCH)} packs se mile · "
        f"manual override: {len(slots)} (⭐ manual, 🤖 auto)\n"
        "Logo ID na ho toh normal emoji dikhega. Product logos se "
        "logo pack set karo ya ek product ka custom emoji bhejo.",
        rows)


def emoji_slot_screen(settings, slot):
    slots = normalise_emoji_slots(settings.get("emoji_slots"))
    current = slots.get(slot)
    if slot in PAYMENTS and not current:
        current = (display_slots(settings).get("_brand_pack") or {}).get(slot)
    return Screen(
        f"⭐ Slot: {slot} (fallback {EMOJI_SLOTS[slot]})\n"
        f"Status: {'premium emoji set hai' if current else 'set nahi hai'}",
        [[("✍️ Premium emoji bhejo", f"prompt:emoji:{slot}")],
         [("🗑 Clear karo", f"emoji_clear:{slot}")],
         [("⬅️ Emojis", "emojis")]])


def brand_list_screen(settings, state, page=0):
    entries = normalise_selection(settings.get("selected"))
    brands = normalise_brand_emojis(settings.get("brand_emojis"))
    if not entries:
        return Screen("🏷 Pehle Products se product select karo, "
                      "phir uska brand emoji set hoga.",
                      [[("🛍 Products", "products:0")],
                       [("⬅️ Emojis", "emojis")]])
    pages = max(1, (len(entries) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(page, 0), pages - 1)
    buttons = [[(f"{'⭐' if e['key'] in brands else '⬜'} {e['key']}",
                 f"brand:{state.key_token(e['key'])}")]
               for e in entries[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]]
    nav = []
    if page > 0:
        nav.append(("⬅️ Prev", f"brand_list:{page - 1}"))
    nav.append((f"{page + 1}/{pages}", "noop"))
    if page < pages - 1:
        nav.append(("Next ➡️", f"brand_list:{page + 1}"))
    buttons += [nav, [("⬅️ Emojis", "emojis")]]
    return Screen("🏷 Product tap karo, phir uska premium brand emoji "
                  "bhej do. Woh product ke naam se pehle automatic aayega.",
                  buttons)


def brand_screen(settings, state, key):
    brands = normalise_brand_emojis(settings.get("brand_emojis"))
    token = state.key_token(key)
    return Screen(
        f"🏷 Brand emoji: {key}\n"
        f"Status: {'set hai' if key in brands else 'set nahi hai'}",
        [[("✍️ Premium emoji bhejo", f"prompt:brand:{token}")],
         [("🗑 Clear karo", f"brand_clear:{token}")],
         [("⬅️ Brand list", "brand_list")]])


def status_screen(settings, info, now=None):
    selected = normalise_selection(settings.get("selected"))
    last_posted = settings.get("last_posted") or {}
    safety = safety_line(settings, now)
    recovery = recovery_interval(settings)
    remaining = post_delay(settings, now=now)
    spacing = ""
    if recovery > settings.get("interval_seconds", 30):
        spacing = f"Agli successful post ke baad interval: {recovery} sec\n"
    elif not safety and settings.get("enabled") and remaining:
        spacing = f"Agli auto post ~{remaining} sec mein\n"
    errors = (settings.get("safety") or {}).get("consecutive_errors", 0)
    text = (
        "📊 Status\n"
        f"Poster: {'ON' if settings.get('enabled') else 'OFF'} · "
        f"every {settings.get('interval_seconds', 30)} sec\n"
        + (f"{safety}\n" if safety else "Safety: ✅ koi pause nahi\n")
        + spacing
        + f"Lagataar send errors: {errors}\n"
        f"Headlines: "
        f"{'ON' if settings.get('headlines_enabled', True) is not False else 'OFF'}"
        f" · agla: {pick_headline(settings) or '-'}\n"
        f"Group: {settings.get('group_target') or '(set nahi)'}\n"
        f"Selected: {len(selected)} products\n"
        f"Sold-out items: {'Show all' if include_sold_out(settings) else 'Per item'}\n"
        f"Prices: {'ON' if show_prices(settings) else 'OFF'} · "
        f"Payments: {'ON' if show_payments(settings) else 'OFF'}\n"
        f"Price format: {price_label('1.90', usdt=show_usdt(settings))}\n"
        f"Price source: {'Reseller API' if reseller_mode(settings) else 'Retail'}\n"
        f"Footer: {settings.get('footer_mode') or 'bot'} "
        f"(@{settings.get('bot_username') or 'TheCupponsStoreBot'})\n"
        f"Delete previous: {settings.get('delete_previous', True)} · "
        f"Edit instead: {settings.get('edit_instead', False)}\n"
        f"Auto logos: {'ON' if settings.get('auto_logos', True) is not False else 'OFF'}"
        f" · logo sources: {info.get('logo_sources') or 'preview/post ke baad'}\n"
        f"Premium slots: auto "
        f"{len(normalise_emoji_slots(settings.get('auto_emoji_slots')))} · "
        f"manual {len(normalise_emoji_slots(settings.get('emoji_slots')))}"
        f" · {info.get('auto_emoji') or 'auto-fetch startup par hota hai'}\n"
        f"Last post: {info.get('last_post') or 'abhi tak nahi'}\n"
        f"Last catalog fetch: {info.get('last_fetch') or 'kabhi nahi'}"
    )
    rows = [[("🔄 Refresh", "status")]]
    if safety and not flood_active(settings, now):
        rows.insert(0, [("▶️ Resume posting",
                         "resume_safety")])
    rows.append(_back())
    return Screen(text, rows)


# ---------- transitions: callback / prompt -> settings patch ----------

@dataclass
class Transition:
    patch: dict = field(default_factory=dict)   # Supabase settings update
    screen: str = "home"                        # next screen name
    page: int = 0
    prompt: str = ""                            # pending text prompt kind
    action: str = ""                            # post_now / preview / ""
    notice: str = ""                            # callback toast text
    slot: str = ""
    key: str = ""


def apply_callback(data, settings, state):
    """Button tap -> Transition. Pure: caller saves patch, shows screen."""
    data = str(data or "")
    if data == "noop":
        return Transition(screen="", notice="")
    if data == "home":
        return Transition(screen="home")
    if data in ("layout", "muse"):
        return Transition(screen=data)
    if data in ("layout_preview", "muse_preview"):
        return Transition(action="preview", screen=data.split("_")[0])
    if data.startswith("layout:"):
        mode = data.split(":", 1)[1]
        if mode not in LAYOUTS:
            return Transition(screen="layout")
        slots = display_slots(settings)
        slots["_layout"] = mode
        return Transition(patch={"emoji_slots": slots}, screen="layout",
                          notice=f"{LAYOUTS[mode]} saved")
    if data == "muse_reset":
        slots = display_slots(settings)
        slots.pop("_muse_logo", None)
        return Transition(patch={"emoji_slots": slots}, screen="muse", notice="Default logo restored")
    if data.startswith(("edititem:", "move:", "unalias:", "item_preview:")):
        key = state.resolve(data.rsplit(":", 1)[-1])
        items = normalise_selection(settings.get("selected"))
        pos = next((i for i, entry in enumerate(items) if entry["key"] == key), None)
        if pos is None:
            return Transition(screen="selected", notice="Selected list refresh karo")
        edit = Transition(screen="item", key=key)
        if data.startswith("move:"):
            dest = {"up": pos - 1, "down": pos + 1, "top": 0}.get(data.split(":")[1], pos)
            if 0 <= dest < len(items) and dest != pos:
                items.insert(dest, items.pop(pos))
                edit.patch = {"selected": items}
        elif data.startswith("unalias:"):
            slots, names = display_slots(settings), display_names(settings)
            names.pop(key, None)
            slots["_names"] = names
            edit.patch = {"emoji_slots": slots}
        elif data.startswith("item_preview:"):
            edit.action = "preview"
        return edit
    if data == "toggle_on":
        on = not settings.get("enabled")
        return Transition(patch={"enabled": on}, screen="home",
                          notice="Poster ON ▶️" if on else "Poster OFF ⏹")
    if data == "toggle_stock":
        slots = display_slots(settings)
        slots["_show_stock"] = visible = not show_stock(settings)
        return Transition(patch={"emoji_slots": slots}, screen="home",
                          notice="Stock visible" if visible else "Stock labels hidden")
    if data == "toggle_usdt":
        slots = display_slots(settings)
        slots["_show_usdt"] = usdt = not show_usdt(settings)
        notice = f"Price format: {price_label('1.90', usdt=usdt)}"
        if not show_prices(settings):
            notice += " · Turn Prices ON to show amounts"
        return Transition(patch={"emoji_slots": slots}, screen="home", notice=notice)
    if data in ("toggle_prices", "toggle_payments"):
        slots = display_slots(settings)
        if data == "toggle_prices":
            slots["_show_prices"] = not show_prices(settings)
            notice = "Prices visible" if slots["_show_prices"] else "Prices hidden from posts"
        else:
            slots["_show_payments"] = not show_payments(settings)
            notice = "Payment methods visible" if slots["_show_payments"] else "Payment methods hidden"
        return Transition(patch={"emoji_slots": slots}, screen="home", notice=notice)
    if data == "logo_setup":
        return Transition(screen="logo_setup")
    if data == "create_logos":
        return Transition(action="create_logos", screen="logo_setup")
    if data == "toggle_delete":
        value = not settings.get("delete_previous", True)
        return Transition(patch={"delete_previous": value}, screen="home",
                          notice=f"Delete previous: {'ON' if value else 'OFF'}")
    if data == "toggle_edit":
        value = not settings.get("edit_instead", False)
        return Transition(patch={"edit_instead": value}, screen="home",
                          notice=f"Edit instead: {'ON' if value else 'OFF'}")
    if data == "post_now":
        return Transition(screen="home", action="post_now")
    if data == "preview":
        return Transition(screen="home", action="preview")
    if data == "send_test":
        # Exact list admin chat me test ke roop me; group me kuch nahi jata,
        # aur group post me kabhi buttons/URL nahi hote.
        return Transition(screen="home", action="send_test")
    if data == "interval":
        return Transition(screen="interval")
    if data.startswith("interval:"):
        sec = max(int(data.split(":", 1)[1]), MIN_INTERVAL)
        return Transition(patch={"interval_seconds": sec}, screen="interval",
                          notice=f"Interval: {sec} sec")
    if data == "group":
        return Transition(screen="group")
    if data == "group_clear":
        return Transition(patch={"group_target": ""}, screen="group",
                          notice="Group hata diya")
    if data == "footer":
        return Transition(screen="footer")
    if data.startswith("footer:"):
        mode = data.split(":", 1)[1]
        if mode not in FOOTER_MODES:
            return Transition(screen="footer", notice="Galat footer mode")
        if mode == "own" and not (settings.get("own_username") or "").strip():
            return Transition(screen="footer", prompt="own_username",
                              notice="Pehle apna username bhejo")
        return Transition(patch={"footer_mode": mode}, screen="footer",
                          notice=f"Footer: {mode}")
    if data.startswith("products:"):
        return Transition(screen="products", page=int(data.split(":")[1]))
    if data.startswith("selected:"):
        return Transition(screen="selected", page=int(data.split(":")[1]))
    if data.startswith(("soldout:all:", "soldout:item:")):
        _, mode, page = data.split(":")
        slots = display_slots(settings)
        slots["_include_sold_out"] = mode == "all"
        return Transition(patch={"emoji_slots": slots}, screen="selected", page=int(page),
                          notice="All selected items included" if mode == "all"
                          else "Using per-item sold-out settings")
    if data.startswith("toggle:"):
        parts = data.split(":")
        key = state.resolve(parts[1])
        if not key:
            return Transition(screen="products", notice="List purani ho gayi, refresh karo")
        selected, added = toggle_selection(settings.get("selected"), key)
        back = "selected" if len(parts) > 3 else "products"
        return Transition(patch={"selected": selected}, screen=back,
                          page=int(parts[2]) if len(parts) > 2 else 0,
                          notice=f"{key} {'selected ✅' if added else 'hataya'}")
    if data.startswith("always:"):
        parts = data.split(":")
        if include_sold_out(settings):
            return Transition(screen="selected", page=int(parts[2]),
                              notice="Choose Per item to change individual settings.")
        key = state.resolve(parts[1])
        if not key:
            return Transition(screen="selected", notice="List purani ho gayi")
        selected, always = toggle_always(settings.get("selected"), key)
        return Transition(
            patch={"selected": selected}, screen="selected",
            page=int(parts[2]) if len(parts) > 2 else 0,
            notice="Shown when sold out" if always else "Hidden when sold out")
    if data == "emojis":
        return Transition(screen="emojis")
    if data == "auto_emojis":
        # Caller packs fetch karke auto_emoji_slots cache karega.
        return Transition(screen="emojis", action="auto_emojis")
    if data == "toggle_auto_logos":
        value = settings.get("auto_logos", True) is False
        return Transition(patch={"auto_logos": value}, screen="emojis",
                          notice=f"Auto logos: {'ON' if value else 'OFF'}")
    if data.startswith("emoji_slot:"):
        slot = data.split(":", 1)[1]
        if slot not in EMOJI_SLOTS:
            return Transition(screen="emojis", notice="Ye slot ab use nahi hota.")
        return Transition(screen="emoji_slot", slot=slot)
    if data.startswith("emoji_clear:"):
        slot = data.split(":", 1)[1]
        slots = display_slots(settings)
        slots.pop(slot, None)
        return Transition(patch={"emoji_slots": slots}, screen="emojis",
                          notice=f"{slot} emoji clear")
    if data.startswith("brand_list"):
        page = int(data.split(":")[1]) if ":" in data else 0
        return Transition(screen="brand_list", page=page)
    if data.startswith("brand:"):
        key = state.resolve(data.split(":", 1)[1])
        return Transition(screen="brand", key=key or "")
    if data.startswith("brand_clear:"):
        key = state.resolve(data.split(":", 1)[1])
        brands = normalise_brand_emojis(settings.get("brand_emojis"))
        brands.pop(key, None)
        return Transition(patch={"brand_emojis": brands}, screen="brand_list",
                          notice="Brand emoji clear")
    if data == "status":
        return Transition(screen="status")
    if data == "resume_safety":
        if flood_active(settings):
            return Transition(screen="status", notice=safety_line(settings))
        if not safety_status(settings)[0]:
            return Transition(notice="Koi safety pause nahi hai. Status check karo.")
        return Transition(patch={"safety": cleared_safety()}, screen="home",
                          notice="Safety pause hata diya." if settings.get("enabled")
                          else "Safety pause hata diya. Poster abhi OFF hai.")
    if data == "headlines":
        return Transition(screen="headlines")
    if data == "toggle_headlines":
        value = settings.get("headlines_enabled", True) is False
        return Transition(patch={"headlines_enabled": value},
                          screen="headlines",
                          notice=f"Headlines: {'ON' if value else 'OFF'}")
    if data == "headlines_reset":
        return Transition(patch={"headlines": [], "headline_index": 0},
                          screen="headlines",
                          notice="Default sale headlines wapas aa gayi")
    if data.startswith("prompt:"):
        return Transition(screen="", prompt=data[len("prompt:"):])
    return Transition(screen="home", notice="Samajh nahi aaya")


PROMPT_TEXTS = {
    "muse_emoji": "MUSE AI ke liye ek Telegram custom emoji bhejo. Cancel ke liye /cancel.",
    "muse_image": "Apna logo PNG/JPG mein bhejo (5 MB tak). Public pack banane se "
                  "pehle confirm karna hoga. Cancel ke liye /cancel.",
    "interval": "Custom interval seconds me bhejo (jaise 45). Minimum 20.",
    "group": "Promotion group ka @username ya ID bhejo (jaise @my_promo_group).",
    "bot_username": "Bot ka username bhejo (jaise @TheCupponsStoreBot).",
    "own_username": "Apna username bhejo (jaise @tumhara_username).",
    "footer_text": "Custom footer text bhejo. URL mat likhna - group restrict karta hai.",
    "headlines": ("Apni headlines bhejo, EK line me EK headline "
                  "(Enter dabakar agli line). Ye default pool ko replace "
                  "kar dengi. URL mat likhna. Example:\n"
                  "🔥 BIG SALE IS LIVE\nPREMIUM PICKS"),
}


def prompt_text(prompt):
    if prompt.startswith("alias:"):
        return "Short name bhejo (1–50 characters, bina URL). Cancel ke liye /cancel."
    if prompt.startswith("emoji:"):
        return (f"⭐ Ab '{prompt[6:]}' slot ke liye apna premium emoji "
                "bhej do (sirf emoji wala message).")
    if prompt.startswith("brand:"):
        return "🏷 Ab is product ka premium brand emoji bhej do (sirf emoji)."
    return PROMPT_TEXTS.get(prompt, "Value bhejo.")


def _clean_username(text):
    return re.sub(r"[^A-Za-z0-9_]", "", str(text or "").strip().lstrip("@"))


def apply_prompt(prompt, text, settings, state):
    """Text reply -> Transition (emoji prompts handled by caller, jise
    message entities chahiye hote hain)."""
    text = str(text or "").strip()
    if prompt.startswith("alias:"):
        key = state.resolve(prompt.split(":", 1)[1])
        if not key or not any(p["key"] == key for p in normalise_selection(settings.get("selected"))):
            return Transition(screen="selected", notice="Selected list refresh karo")
        label = " ".join(text.split())
        if (not 1 <= len(label) <= 50 or label != strip_urls(label)
                or re.search(r"[<>@]|\b[\w-]+\.[a-zA-Z]{2,}\b", label)):
            return Transition(screen="item", key=key, notice="1–50 characters ka naam bina link bhejo.")
        slots, names = display_slots(settings), display_names(settings)
        names[key] = label
        slots["_names"] = names
        return Transition(patch={"emoji_slots": slots}, screen="item", key=key,
                          notice="Short name saved ✅")
    if prompt == "interval":
        if not text.isdigit():
            return Transition(screen="interval", notice="❌ Sirf number bhejo, jaise 45")
        sec = max(int(text), MIN_INTERVAL)
        return Transition(patch={"interval_seconds": sec}, screen="interval",
                          notice=f"Interval: {sec} sec")
    if prompt == "group":
        group = text.replace("https://t.me/", "@").replace("http://t.me/", "@")
        group = group.split()[0] if group.split() else ""
        if not group:
            return Transition(screen="group", notice="❌ Group @username bhejo")
        return Transition(patch={"group_target": group}, screen="group",
                          notice=f"Group set: {group}")
    if prompt in ("bot_username", "own_username"):
        name = _clean_username(text)
        if not name:
            return Transition(screen="footer", notice="❌ Sahi username bhejo")
        patch = {prompt: name}
        if prompt == "own_username":
            patch["footer_mode"] = "own"
        return Transition(patch=patch, screen="footer",
                          notice=f"@{name} set ✅")
    if prompt == "footer_text":
        if not text:
            return Transition(screen="footer", notice="❌ Footer text khaali hai")
        return Transition(patch={"footer_text": text, "footer_mode": "custom"},
                          screen="footer", notice="Custom footer set ✅")
    if prompt == "headlines":
        pool = normalise_headlines(text)
        if not pool:
            return Transition(screen="headlines",
                              notice="❌ Koi headline nahi mili, ek line me "
                                     "ek headline bhejo")
        return Transition(
            patch={"headlines": pool, "headline_index": 0,
                   "headlines_enabled": True},
            screen="headlines",
            notice=f"✅ {len(pool)} custom headlines set, rotation shuru")
    return Transition(screen="home", notice="Samajh nahi aaya")
