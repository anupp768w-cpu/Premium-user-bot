"""Core posting logic, independent of Telegram/Supabase adapters.

bot.py injects: fetch_products(), a sender (send/edit/delete), alert(),
and save_state(). That keeps the cycle rules unit-testable with mocks:

- fresh catalog every cycle; fetch failure -> skip + alert, never stale
- all selected products by default, with optional per-product stock filtering
- delete previous list after the new one lands (default on)
- edit-instead option; panel changes apply next cycle (settings re-read)
"""

import math
import random
import re
import time
from dataclasses import dataclass, field

from logos import (PAYMENTS, brand_slug, display_names, display_slots, include_sold_out, reseller_mode,
                   show_payments, show_prices, show_stock, show_usdt, with_logos)
from design import Design
from wording import message_text
from autoemoji import logo_source_counts, merge_slots
from catalog import CatalogError, normalise_selection, select_products, strip_urls
from render import (
    catalog_name, contains_amount, footer_parts, normalise_brand_emojis, normalise_emoji_slots,
    normalise_headlines, pick_headline, render_list,
)

MIN_INTERVAL = 20          # floor, taaki Anup ka 30s cycle chal sake
DEFAULT_INTERVAL = 30
SHORT_WAIT = 60
RECOVERY_INTERVAL = 300
MAX_RECOVERY_INTERVAL = 1800

DEFAULT_SETTINGS = {
    "enabled": False,
    "group_target": "",
    "interval_seconds": DEFAULT_INTERVAL,
    "jitter_seconds": 10,
    "selected": [],
    "emoji_slots": {},        # manual premium slot overrides
    "auto_emoji_slots": {},   # packs se auto-fetched, cache
    "brand_emojis": {},       # manual per-product overrides
    "auto_logos": True,       # product logo/icon automatic
    "footer_mode": "bot",
    "bot_username": "TheCupponsStoreBot",
    "own_username": "",
    "footer_text": "",
    "delete_previous": True,
    "edit_instead": False,
    "last_posted": {},
    "headlines": [],          # custom pool; khaali = default sale headlines
    "headlines_enabled": True,
    "headline_index": 0,      # har successful post par +1 (rotation)
    "safety": {},             # auto-safety pause state (persisted)
}


def merge_settings(raw):
    settings = dict(DEFAULT_SETTINGS)
    if isinstance(raw, dict):
        settings.update({k: v for k, v in raw.items() if v is not None})
    settings["selected"] = normalise_selection(settings.get("selected"))
    if isinstance(settings["emoji_slots"], dict):
        settings["emoji_slots"] = settings["emoji_slots"].copy()
    try:
        settings["interval_seconds"] = max(
            int(settings.get("interval_seconds") or DEFAULT_INTERVAL), MIN_INTERVAL)
    except (TypeError, ValueError):
        settings["interval_seconds"] = DEFAULT_INTERVAL
    if not isinstance(settings.get("last_posted"), dict):
        settings["last_posted"] = {}
    settings["headlines"] = normalise_headlines(settings.get("headlines"))
    settings["headlines_enabled"] = \
        settings.get("headlines_enabled", True) is not False
    try:
        settings["headline_index"] = max(
            int(settings.get("headline_index") or 0), 0)
    except (TypeError, ValueError):
        settings["headline_index"] = 0
    settings["safety"] = normalise_safety(settings.get("safety"))
    return settings


# ---------- auto safety (account safe rahe) ----------
#
# FloodWait: Telegram ka wait. SlowMode: wait + 2 sec buffer. Phir
# automatic resume. Mute/ban/private group: manual pause - panel se
# Resume dabane tak koi retry nahi (har 30 sec try karne se account aur
# risk me padega). Baaki send errors: exponential backoff 30->60->120->
# 240->300 sec, lagataar 5 fail par manual safety pause + alert.
# State settings me persist hota hai, restart par bhi pause yaad rehta hai.

MAX_CONSECUTIVE_ERRORS = 5
BACKOFF_BASE = 30
BACKOFF_MAX = 300

_MUTE_ERRORS = ("ChatWriteForbiddenError", "UserBannedInChannelError",
                "ChannelPrivateError")


def normalise_safety(raw):
    if not isinstance(raw, dict):
        raw = {}
    try:
        paused_until = float(raw.get("paused_until") or 0)
    except (TypeError, ValueError):
        paused_until = 0.0
    try:
        errors = max(int(raw.get("consecutive_errors") or 0), 0)
    except (TypeError, ValueError):
        errors = 0
    return {"paused_until": paused_until,
            "reason": str(raw.get("reason") or ""),
            "consecutive_errors": errors,
            "manual": bool(raw.get("manual"))}


def safety_status(settings, now=None):
    """(paused, reason, paused_until, manual) - abhi post rukna chahiye?"""
    safety = normalise_safety((settings or {}).get("safety"))
    now = time.time() if now is None else now
    if safety["manual"]:
        return True, safety["reason"], safety["paused_until"], True
    if safety["paused_until"] > now:
        return True, safety["reason"], safety["paused_until"], False
    return False, safety["reason"], safety["paused_until"], False


def legacy_flood_wait(settings, now=None):
    """Only pre-diagnostics timers lack an RPC name or attempt marker."""
    paused, reason, _, manual = safety_status(settings, now)
    return paused and not manual and bool(re.fullmatch(r"FloodWait [0-9]+s", reason))


def recovery_interval(settings):
    """Apply once, on the first successful post after a long send wait.

    Existing Supabase rows store the RPC and original duration in reason.
    Success clears that field, so restarts cannot repeatedly double the gap.
    """
    current = settings.get("interval_seconds", DEFAULT_INTERVAL)
    reason = (settings.get("safety") or {}).get("reason", "")
    match = re.fullmatch(r"FloodWait ([0-9]+)s \(SendMessageRequest\)", reason)
    if not match or int(match[1]) <= SHORT_WAIT:
        return current
    increased = min(MAX_RECOVERY_INTERVAL, max(RECOVERY_INTERVAL, 2 * current))
    return max(current, increased)


def post_delay(settings, *, manual=False, now=None):
    """Remaining gap since the last successful regular post, across restarts."""
    last = settings.get("last_posted") or {}
    if last.get("group") != settings.get("group_target"):
        return 0
    now = time.time() if now is None else now
    try:
        sent_at = float(last["sent_at"])
        extra = float(last.get("jitter", 0))
    except (KeyError, ValueError, TypeError, OverflowError):
        return 0
    if not 0 < sent_at <= now or not 0 <= extra <= 60:
        return 0
    gap = MIN_INTERVAL if manual else settings.get("interval_seconds", DEFAULT_INTERVAL) + extra
    return max(0, math.ceil(sent_at + gap - now))


def classify_send_error(exc):
    """Telethon error -> (kind, seconds). Naam se pehchante hain taaki
    core Telegram import ke bina mock-test ho sake.
    kind: flood | slowmode | mute | generic"""
    name = type(exc).__name__
    seconds = getattr(exc, "seconds", None)
    try:
        seconds = int(seconds) if seconds is not None else None
    except (TypeError, ValueError):
        seconds = None
    if name == "SlowModeWaitError":
        return "slowmode", seconds or 60
    if name in ("FloodWaitError", "FloodPremiumWaitError", "FloodTestPhoneWaitError"):
        return "flood", seconds or 60
    if name in _MUTE_ERRORS:
        return "mute", None
    return "generic", None


def apply_send_error(safety, exc, now=None):
    """Send fail -> (naya safety state, admin alert text ya None)."""
    now = time.time() if now is None else now
    safety = normalise_safety(safety)
    kind, seconds = classify_send_error(exc)
    if kind == "flood":
        request = getattr(exc, "request", None)
        method = type(request).__name__ if request is not None else "request unknown"
        safety.update(paused_until=now + seconds, manual=False,
                      reason=f"FloodWait {seconds}s ({method})")
        if seconds <= SHORT_WAIT:
            return safety, None  # Scheduler resumes automatically. Status still shows the wait.
        return safety, (
            f"⏳ FloodWait ({method}) — {seconds} sec. "
            "Status mein bacha hua time dekho. Poster ON hai to wait ke baad khud chalega.")
    if kind == "slowmode":
        pause = seconds + 2
        safety.update(paused_until=now + pause, manual=False,
                      reason=f"SlowMode {seconds}s")
        return safety, (
            f"🛑 Group slowmode: {seconds} sec wait karna padega. "
            f"Posting {pause} sec pause hai, phir automatic resume hoga.")
    if kind == "mute":
        safety.update(paused_until=0, manual=True,
                      reason=f"Mute/ban ({type(exc).__name__})")
        return safety, (
            "🛑 Group me post nahi ho raha — mute/ban ya group private "
            f"lagta hai ({type(exc).__name__}). Posting safety-pause par "
            "hai, baar-baar try nahi hoga. Group check karke panel se "
            "▶️ Resume dabao.")
    errors = safety["consecutive_errors"] + 1
    safety["consecutive_errors"] = errors
    if errors >= MAX_CONSECUTIVE_ERRORS:
        safety.update(paused_until=0, manual=True,
                      reason=f"{errors} lagataar send errors")
        return safety, (
            f"🛑 Lagataar {errors} baar post fail hua "
            f"(last: {type(exc).__name__}: {exc}). Account safe rakhne ke "
            "liye posting safety-pause par hai. Problem check karke panel "
            "se ▶️ Resume dabao.")
    backoff = min(BACKOFF_BASE * (2 ** (errors - 1)), BACKOFF_MAX)
    safety.update(paused_until=now + backoff, manual=False,
                  reason=f"Send error {errors}/{MAX_CONSECUTIVE_ERRORS}, "
                         f"backoff {backoff}s")
    return safety, None  # har chhote error par alert spam nahi


def record_send_success(safety):
    """Successful post: error counter reset, timed pause clear."""
    safety = normalise_safety(safety)
    safety.update(paused_until=0, reason="", consecutive_errors=0)
    return safety


def cleared_safety():
    return {"paused_until": 0, "reason": "", "consecutive_errors": 0,
            "manual": False}


def jitter(settings):
    try:
        top = int(settings.get("jitter_seconds", 10))
    except (TypeError, ValueError):
        top = 10
    return random.uniform(0, max(0, min(top, 60)))


@dataclass
class PostPlan:
    text: str
    entities: list
    items: list
    missing: list = field(default_factory=list)
    hidden: list = field(default_factory=list)
    logo_counts: dict = field(default_factory=dict)
    headline: str = ""


class SkipCycle(Exception):
    """Is cycle me post nahi jayega; message owner alert ke liye hai."""


def manual_logos(settings, items):
    brands = normalise_brand_emojis(settings.get("brand_emojis"))
    muse = normalise_brand_emojis({"muse": display_slots(settings).get("_muse_logo")}).get("muse")
    if muse:
        for item in items:
            if brand_slug(item) == "museai":
                brands.setdefault(item["key"], muse)
    return brands


def build_plan(settings, products):
    if not settings.get("selected"):
        raise SkipCycle("Koi product select nahi hai. Panel me Products se "
                        "select karo, phir post hoga.")
    items, missing, hidden = select_products(
        products, settings["selected"], include_sold_out=include_sold_out(settings))
    reseller = reseller_mode(settings)
    if any(item.get("reseller", False) != reseller for item in items):
        raise SkipCycle("The catalog does not match the selected pricing mode. Refresh the list.")
    if not items:
        source = "reseller API" if reseller else "retail catalog"
        raise SkipCycle(f"No items to post. Missing from the {source}: {len(missing)}. "
                        f"Hidden by sold-out settings: {len(hidden)}. Check Selected.")
    footer = footer_parts(
        mode=settings.get("footer_mode") or "bot",
        bot_username=settings.get("bot_username"),
        own_username=settings.get("own_username") or "",
        custom_text=settings.get("footer_text") or "",
    )
    # Premium slots automatic aate hain (packs se cached); manual
    # override hamesha jeet-ta hai. Product logos bhi automatic hain.
    slots = merge_slots(
        normalise_emoji_slots(settings.get("emoji_slots")),
        normalise_emoji_slots(settings.get("auto_emoji_slots")))
    pack = display_slots(settings).get("_brand_pack")
    if isinstance(pack, dict):
        for slug in PAYMENTS:
            if slug in pack:
                slots.setdefault(slug, pack[slug])
    brands = manual_logos(settings, items)
    auto_logos = settings.get("auto_logos", True) is not False
    items = with_logos(items, settings)
    headline = pick_headline(settings)  # rotating BIG sale headline
    design = Design.current(settings)
    names = display_names(settings)
    prices = show_prices(settings)
    if not prices or reseller:
        if footer and contains_amount(footer.get("text", "")):
            footer = None
        # Use the same cleaned names in the introduction and the product rows.
        names = {item["key"]: (catalog_name(strip_urls(names.get(item["key"])))
                               or catalog_name(item["name"]) or "Product")
                 for item in items}
    stock_visible = show_stock(settings)
    usdt = show_usdt(settings)
    intro, action = message_text(design, int(settings.get("headline_index") or 0),
                                 items, names, prices=prices, show_stock=stock_visible, usdt=usdt)
    if action and footer and footer.get("label") == "Order via":
        footer = {**footer, "label": action}
    text, entities = render_list(
        items, footer=footer, emoji_slots=slots, brand_emojis=brands,
        auto_logos=auto_logos, headline=headline, show_stock=stock_visible,
        layout=design.layout, template=design.template, style=design.style,
        names=names, intro=intro, show_prices=prices, show_payments=show_payments(settings),
        reseller=reseller, usdt=usdt)
    if len(text) > 4096:
        raise SkipCycle("List 4096 characters se badi hai. Compact layout, short names "
                        "ya kam products select karo.")
    return PostPlan(text=text, entities=entities, items=items,
                    missing=missing, hidden=hidden,
                    logo_counts=logo_source_counts(items, brands, auto_logos),
                    headline=headline or "")


async def run_cycle(settings, fetch_products, sender, alert, save_state,
                    force=False, save_patch=None, now=None):
    """Ek list post. Return bheja gaya message_id ya None (skip/fail).

    sender protocol (async): send(plan)->id, edit(id, plan)->id,
    delete(id). alert(text) owner ko batata hai. save_state(last_posted)
    persist karta hai. save_patch(dict) safety/headline_index jaise
    settings persist karta hai (na mile to sirf memory me rehta hai).

    Only an explicit Post Now can check a legacy, unidentified wait once.
    Never retry a known Telegram wait or a manual pause here.
    """
    checked_at = time.time() if now is None else now

    async def persist(patch):
        settings.update(patch)
        if save_patch is not None:
            try:
                await save_patch(patch)
            except Exception as e:  # post ho gaya, save fail par crash nahi
                print(f"settings patch save nahi hua {patch!r}: {e!r}")
                return False
        return True

    paused, reason, paused_until, manual = safety_status(settings, checked_at)
    legacy_check = force and legacy_flood_wait(settings, checked_at)
    if paused and not legacy_check:
        if manual:
            await alert(
                f"🛑 Safety pause active hai ({reason}). Post nahi gaya. "
                "Problem check karke panel se ▶️ Resume dabao, phir post hoga.")
        else:
            remaining = max(int(paused_until - checked_at), 0)
            await alert(
                f"🛑 Safety pause active hai ({reason}), abhi ~{remaining} "
                "sec bache hain. Post nahi gaya; pause khatam hote hi "
                "Poster ON hai to automatic resume hoga.")
        return None
    if not settings.get("group_target"):
        await alert("Koi group set nahi hai. Panel me Group se set karo.")
        return None
    if not force and not settings.get("enabled"):
        return None
    try:
        products = await fetch_products()
    except CatalogError as e:
        await alert(f"Live catalog nahi mila, is cycle me post skip kiya "
                    f"(purana price post nahi hoga). {e}")
        return None
    try:
        plan = build_plan(settings, products)
    except SkipCycle as e:
        await alert(str(e))
        return None

    last_posted = dict(settings.get("last_posted") or {})
    prev_id = (last_posted.get("message_id")
               if last_posted.get("group") == settings["group_target"] else None)
    if legacy_check:
        # Keep the deadline in storage until success. A restart or a failed
        # send must not re-arm this check or enable automatic retry.
        marked = dict(settings["safety"], reason=reason + " (Post Now tried)")
        if save_patch is None:
            return None
        try:
            await save_patch({"safety": marked})
        except Exception:
            await alert("Post Now ka status save nahi hua. Post nahi bheja.")
            return None
        settings["safety"] = marked
    message_id = None
    try:
        if settings.get("edit_instead") and prev_id:
            try:
                message_id = await sender.edit(int(prev_id), plan)
            except Exception as e:
                if type(e).__name__ == "MessageNotModifiedError":
                    # Telegram already has this exact list. Never repost it.
                    message_id = int(prev_id)
                elif legacy_check or type(e).__name__ not in (
                        "MessageIdInvalidError", "MessageEditTimeExpiredError"):
                    raise
        if message_id is None:
            message_id = await sender.send(plan)
    except Exception as e:
        # Auto safety: pause/backoff persist karo, admin ko batao,
        # is cycle me aur try nahi hoga.
        if legacy_check and classify_send_error(e)[0] == "generic":
            await alert(f"Post Now fail ({type(e).__name__}). Purana timer abhi active hai.")
            return None
        safety, note = apply_send_error(settings.get("safety"), e, now)
        await persist({"safety": safety})
        if note:
            await alert(note)
        else:
            print(f"send fail, backoff pause: {e!r}")
        return None
    if settings.get("delete_previous", True) and prev_id \
            and int(prev_id) != int(message_id):
        try:
            await sender.delete(int(prev_id))
        except Exception as e:
            print(f"purana post delete nahi hua: {e!r}")
    last_posted = {"group": settings["group_target"],
                   "message_id": message_id,
                   "sent_at": time.time() if now is None else now,
                   "jitter": jitter(settings),
                   "keys": [p["key"] for p in plan.items]}
    await save_state(last_posted)
    # Success: error counter reset + agla headline (rotation persist).
    patch = {"safety": record_send_success(settings.get("safety"))}
    interval = recovery_interval(settings)
    if interval > settings.get("interval_seconds", DEFAULT_INTERVAL):
        patch["interval_seconds"] = interval
    if plan.headline or Design.current(settings).rotates:
        patch["headline_index"] = int(settings.get("headline_index") or 0) + 1
    saved = await persist(patch)
    if "interval_seconds" in patch:
        if saved:
            await alert(f"FloodWait ke baad auto-post interval {interval} sec kiya hai. "
                        "Panel → Interval se badal sakte ho.")
        else:
            await alert(f"Post gaya, lekin interval save nahi hua. Panel → Interval "
                        f"mein {interval} sec set karo.")
    return message_id
