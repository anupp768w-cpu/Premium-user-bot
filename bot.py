"""Cuppons Store group ads userbot - fresh build.

Two Telegram clients, one service:
  1. User client (Telethon StringSession): posts the premium selected-
     products list to a regular group or a manually approved Stars group. Group post me kabhi inline
     buttons ya URL nahi jate (user account buttons bhej bhi nahi sakta).
  2. Control bot (ek NAYA alag BotFather bot, CONTROL_BOT_TOKEN env):
     inline-button panel sirf ADMIN_ID ke liye. Ye Cuppons Store bot
     NAHI hai - store bot ka username sirf group list ke footer text me
     aata hai. Saara control buttons se hota hai - on/off, post now,
     preview, send test, interval, group, product selection, always-show
     toggles, footer, delete-previous, premium emoji slots, status.

Settings Supabase `userbot_settings` table me rehte hain; poster loop har
cycle fresh settings + fresh live catalog padhta hai, isliye panel changes
bina restart agle cycle se apply hote hain. Secrets sirf env se aate hain.
"""

import asyncio
import logging
import os
import secrets
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import httpx
from telethon import Button, TelegramClient, events
from telethon.errors import DocumentInvalidError, FloodWaitError, MessageNotModifiedError
from telethon.sessions import StringSession
from telethon.tl.functions.messages import GetStickerSetRequest
from telethon.tl.types import (
    InputStickerSetShortName, MessageEntityBlockquote, MessageEntityBold,
    MessageEntityCode, MessageEntityCustomEmoji,
    MessageEntityItalic, MessageEntityMention, MessageEntityStrike,
)

import panel as panel_mod
from design import Design
from stars import StarsPanel, check_regular_group
from logo_pack import PackError, prepare_muse_png, publish_muse_logo, sync_pack
from logos import PACK_EMOJIS, display_slots, include_sold_out, reseller_mode, show_prices, show_stock, with_logos
from autoemoji import (
    AUTO_PACKS, SLOT_MATCH, logo_counts_text, logo_source_counts, match_auto_slots,
)
from catalog import CatalogError, parse_catalog, select_products
from core import (
    SkipCycle, build_plan, jitter, legacy_flood_wait, manual_logos, merge_settings, run_cycle,
    post_delay, safety_status,
)
from panel import (
    PanelState, apply_callback, apply_prompt, is_admin, prompt_text,
    safety_line,
)
from render import (
    EMOJI_SLOTS, extract_custom_emoji, normalise_brand_emojis,
    normalise_emoji_slots,
)

log = logging.getLogger("cuppons-userbot")
IST = timezone(timedelta(hours=5, minutes=30))


def _env(name, required=True, default=""):
    value = os.environ.get(name, default).strip()
    if required and not value:
        raise SystemExit(f"Env var {name} set nahi hai. README dekho.")
    return value


API_ID = int(_env("API_ID"))
API_HASH = _env("API_HASH")
SESSION_STRING = _env("SESSION_STRING")
SUPABASE_URL = _env("SUPABASE_URL").rstrip("/")
SUPABASE_KEY = _env("SUPABASE_KEY")  # service_role
STORE_API_URL = _env("STORE_API_URL", required=False,
                     default="https://cupponsstore.shop/w/api/products")
# Never forward the wallet-capable reseller key to the configurable retail URL.
RESELLER_PRODUCTS_URL = "https://cupponsstore.shop/api/v1/products"
RESELLER_API_KEY = _env("RESELLER_API_KEY", required=False)
CONTROL_BOT_TOKEN = _env("CONTROL_BOT_TOKEN", required=False)      # control panel bot
ADMIN_ID = int(_env("ADMIN_ID", required=False, default="0") or 0)
PORT = int(os.environ.get("PORT", "10000"))

SETTINGS_URL = f"{SUPABASE_URL}/rest/v1/userbot_settings?id=eq.1"
SB_HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json",
    "Prefer": "return=representation",
}

user_client: TelegramClient
control_bot: TelegramClient | None = None
stars_panel: StarsPanel | None = None
http: httpx.AsyncClient
panel_state = PanelState()
panel_message_id = None
info = {"last_fetch": "", "last_post": "", "catalog_at": 0.0,
        "logo_sources": "", "auto_emoji": ""}
_auto_emoji_attempt = {"at": 0.0}
_premium = {"value": False, "at": 0.0}
_last_alert = {}
_logo_lock = asyncio.Lock()
_panel_settings_lock = asyncio.Lock()


# ---------- settings (Supabase) ----------

# Naye columns (headlines/safety). Agar Anup ne schema.sql dobara run
# nahi kiya to ye columns DB me nahi honge - tab patch fail hone par
# bina naye columns ke retry hota hai aur values memory me rehti hain,
# taaki deploy crash na ho aur safety pause bhi yaad rahe. Schema
# dobara run karte hi sab DB me persist hone lagega.
NEW_COLUMNS = ("headlines", "headlines_enabled", "headline_index", "safety")
_local_overrides = {}
_schema_missing = {"value": False, "alerted": False}
_unsaved_wait = None


async def load_settings():
    r = await http.get(SETTINGS_URL + "&select=*", headers=SB_HEADERS)
    r.raise_for_status()
    rows = r.json()
    settings = merge_settings(rows[0] if rows else {})
    if _schema_missing["value"]:
        settings.update(_local_overrides)
        settings = merge_settings(settings)
    # A failed database write must not turn a long Telegram wait into a
    # retry on the next cycle. Never shorten a newer wait read from storage.
    if _unsaved_wait and not settings["safety"]["manual"]:
        if _unsaved_wait["paused_until"] > settings["safety"]["paused_until"]:
            settings["safety"] = _unsaved_wait.copy()
    return settings


async def save_settings(patch):
    global _unsaved_wait
    if not patch:
        return
    for key in NEW_COLUMNS:
        if key in patch:
            _local_overrides[key] = patch[key]
    safety = patch.get("safety")
    if safety and safety.get("reason", "").startswith("FloodWait"):
        _unsaved_wait = safety.copy()
    r = await http.patch(SETTINGS_URL, headers=SB_HEADERS, json=patch)
    if r.status_code < 400:
        if safety is not None:
            _unsaved_wait = None
        return
    if any(key in patch for key in NEW_COLUMNS):
        _schema_missing["value"] = True
        rest = {k: v for k, v in patch.items() if k not in NEW_COLUMNS}
        log.warning("naye columns DB me nahi mile - schema.sql dobara run "
                    "karo; tab tak headlines/safety memory me rahenge")
        if rest:
            r = await http.patch(SETTINGS_URL, headers=SB_HEADERS, json=rest)
            r.raise_for_status()
        if not _schema_missing["alerted"]:
            _schema_missing["alerted"] = True
            await alert("⚠️ Supabase me naye columns nahi mile. SQL Editor "
                        "me schema.sql dobara run karo (data safe rahega) - "
                        "tab tak headlines/safety sirf memory me rahenge, "
                        "restart par reset ho sakte hain.")
        return
    r.raise_for_status()


# ---------- live catalog ----------

async def fetch_products(settings):
    reseller = reseller_mode(settings)
    source = "Reseller API" if reseller else "Retail"
    headers = {"Accept": "application/json"}
    try:
        if reseller:
            if not RESELLER_API_KEY:
                raise CatalogError("Set RESELLER_API_KEY in Render → Environment and redeploy.")
            headers["X-API-Key"] = RESELLER_API_KEY
        url = RESELLER_PRODUCTS_URL if reseller else STORE_API_URL
        r = await http.get(url, headers=headers, follow_redirects=False)
        if reseller and r.status_code in (401, 403):
            raise CatalogError("Reseller access denied. Check RESELLER_API_KEY and API access.")
        r.raise_for_status()
        products = parse_catalog(r.json(), reseller=reseller)
    except CatalogError:
        info["last_fetch"] = f"{source} unavailable"
        raise
    except Exception as e:
        info["last_fetch"] = f"{source} unavailable ({type(e).__name__})"
        raise CatalogError(info["last_fetch"]) from None
    info["last_fetch"] = f"{source} OK {datetime.now(IST):%d %b %H:%M:%S} IST"
    info["catalog_at"] = time.monotonic()
    panel_state.catalog = products
    return products


async def catalog_cached(settings, max_age=60):
    if (panel_state.catalog and panel_state.catalog[0].get("reseller", False) == reseller_mode(settings)
            and time.monotonic() - info["catalog_at"] < max_age):
        return panel_state.catalog
    return await fetch_products(settings)


# ---------- entities / premium ----------

async def user_is_premium():
    if time.monotonic() - _premium["at"] < 3600:
        return _premium["value"]
    try:
        value = bool(getattr(await user_client.get_me(), "premium", False))
    except Exception as e:
        log.warning("premium check failed: %r", e)
        value = False
    _premium.update(value=value, at=time.monotonic())
    return value


def _pack_documents(result):
    """StickerSet result -> [{"id", "alt"}]. Alt document attribute se,
    warna packs ke emoticon mapping se."""
    alt_by_id = {}
    for pack in getattr(result, "packs", None) or []:
        emoticon = getattr(pack, "emoticon", "") or ""
        for doc_id in getattr(pack, "documents", None) or []:
            alt_by_id.setdefault(int(doc_id), emoticon)
    docs = []
    for doc in getattr(result, "documents", None) or []:
        alt = ""
        for attr in getattr(doc, "attributes", None) or []:
            alt = getattr(attr, "alt", "") or alt
            if alt:
                break
        docs.append({"id": int(doc.id),
                     "alt": alt or alt_by_id.get(int(doc.id), "")})
    return docs


async def fetch_auto_emoji_slots(force=False):
    """Premium slot emojis known packs se AUTOMATIC laao aur cache karo.

    Anup ko manually kuch set nahi karna padta. Cache settings me rehta
    hai (auto_emoji_slots), isliye har cycle fetch nahi hota. Koi bhi
    failure (pack na mile, Premium na ho, network) -> unicode fallback,
    poster loop kabhi crash nahi hota. Return cached/fetched slots.
    """
    try:
        settings = await load_settings()
        cached = normalise_emoji_slots(settings.get("auto_emoji_slots"))
        if cached and not force:
            return cached
        if not force and time.monotonic() - _auto_emoji_attempt["at"] < 3600:
            return cached
        _auto_emoji_attempt["at"] = time.monotonic()
        pack_documents = {}
        for pack in AUTO_PACKS:
            try:
                result = await user_client(GetStickerSetRequest(
                    stickerset=InputStickerSetShortName(short_name=pack),
                    hash=0))
                pack_documents[pack] = _pack_documents(result)
            except FloodWaitError as e:
                # Emoji fetch poster ko kabhi na roke - jo mila wahi use
                # karo, baaki unicode fallback.
                log.warning("emoji pack FloodWait %ss, auto-fetch roka",
                            e.seconds)
                break
            except Exception as e:
                log.warning("emoji pack %s fetch fail: %r", pack, e)
        slots = match_auto_slots(pack_documents)
        if slots:
            await save_settings({"auto_emoji_slots": slots})
            info["auto_emoji"] = (
                f"auto slots {len(slots)}/{len(SLOT_MATCH)} "
                f"({datetime.now(IST):%d %b %H:%M} IST)")
            log.info("auto premium emoji slots mile: %s", sorted(slots))
            return slots
        info["auto_emoji"] = "auto slots nahi mile - unicode fallback"
        return cached
    except Exception as e:
        log.warning("auto emoji fetch fail, unicode fallback: %r", e)
        info["auto_emoji"] = "auto-fetch fail - unicode fallback"
        return {}


_ENTITY_TYPES = {"bold": MessageEntityBold, "italic": MessageEntityItalic,
                 "blockquote": MessageEntityBlockquote, "code": MessageEntityCode,
                 "strike": MessageEntityStrike, "mention": MessageEntityMention}


def to_telethon_entities(entities, include_custom):
    out = []
    for e in entities or []:
        if e["type"] == "custom_emoji":
            if include_custom:
                out.append(MessageEntityCustomEmoji(
                    e["offset"], e["length"], int(e["document_id"])))
        elif e["type"] in _ENTITY_TYPES:
            out.append(_ENTITY_TYPES[e["type"]](e["offset"], e["length"]))
    return out


async def send_plan(client, target, plan, *, allow_fallback=True):
    """Exact premium list bhejo. Custom emoji reject ho to unicode fallback."""
    premium = await user_is_premium()
    entities = to_telethon_entities(plan.entities, premium)
    try:
        return await client.send_message(
            target, plan.text, parse_mode=None,
            formatting_entities=entities, link_preview=False)
    except DocumentInvalidError:
        # A timeout has an unknown delivery outcome. Only retry an explicit
        # invalid-document rejection when we actually sent custom emoji.
        if not allow_fallback or not any(isinstance(e, MessageEntityCustomEmoji) for e in entities):
            raise
        log.warning("custom emoji send fail, unicode fallback bhej raha hu")
        return await client.send_message(
            target, plan.text, parse_mode=None,
            formatting_entities=to_telethon_entities(plan.entities, False),
            link_preview=False)


# ---------- poster ----------

# A fresh GroupSender is created every cycle. Reuse only this client's
# last successful group lookup, never a failed lookup or another target.
_GROUP_TTL = 600
_group_cache = None
_cycle_lock = asyncio.Lock()


class GroupSender:
    """run_cycle ka sender: group post, bina buttons, bina URL."""

    def __init__(self, settings):
        self.settings = settings
        self._target = None
        self.single_attempt = legacy_flood_wait(settings)

    async def _entity(self):
        global _group_cache
        if self._target is None:
            raw = self.settings["group_target"].strip()
            if _group_cache is not None:
                client, target, expires, entity = _group_cache
                if client is user_client and target == raw and time.monotonic() < expires:
                    self._target = entity
            if self._target is None:
                _group_cache = None
                entity = await user_client.get_entity(
                    int(raw) if raw.lstrip("-").isdigit() else raw)
                check_regular_group(entity, self.settings)
                _group_cache = (user_client, raw, time.monotonic() + _GROUP_TTL, entity)
                self._target = entity
                return entity
        check_regular_group(self._target, self.settings)
        return self._target

    async def send(self, plan):
        msg = await send_plan(user_client, await self._entity(), plan,
                              allow_fallback=not self.single_attempt)
        return msg.id

    async def edit(self, message_id, plan):
        premium = await user_is_premium()
        msg = await user_client.edit_message(
            await self._entity(), message_id, plan.text, parse_mode=None,
            formatting_entities=to_telethon_entities(plan.entities, premium),
            link_preview=False)
        return msg.id

    async def delete(self, message_id):
        await user_client.delete_messages(await self._entity(), [message_id])


async def alert(text):
    """Owner ko alert (10 min throttle per message), panel bot se warna
    Saved Messages se."""
    now = time.monotonic()
    if now - _last_alert.get(text[:80], -9999) < 600:
        return
    _last_alert[text[:80]] = now
    try:
        if control_bot is not None and ADMIN_ID:
            await control_bot.send_message(ADMIN_ID, f"⚠️ {text}")
        else:
            await user_client.send_message("me", f"⚠️ {text}")
    except Exception as e:
        log.warning("alert fail: %r", e)


async def do_cycle(force=False):
    # Re-read the pause after any simultaneous Post Now / automatic cycle.
    async with _cycle_lock:
        return await _post_cycle(force)


async def post_now():
    """Same explicit owner action for the panel and Saved Messages."""
    if _cycle_lock.locked():
        return "Ek post process ho raha hai. Status check karo."
    async with _cycle_lock:
        settings = await load_settings()
        if safety_status(settings)[0] and not legacy_flood_wait(settings):
            return f"{safety_line(settings)}\nPost Now abhi nahi chalega."
        remaining = post_delay(settings, manual=True)
        if remaining:
            return f"Abhi post gaya hai. Post Now ke liye {remaining} sec baaki hain."
        try:
            message_id = await _post_cycle(force=True, settings=settings)
        except FloodWaitError as exc:
            return f"⏳ FloodWait {exc.seconds}s — Telegram ne rok diya."
        if message_id:
            return "✅ List post gaya."
        safety = safety_line(await load_settings())
        return f"❌ Post nahi gaya.\n{safety or 'Alert/preview dekho.'}"


async def _post_cycle(force, settings=None):
    if settings is None:
        settings = await load_settings()
    # The scheduler may have been waiting on the lock behind Post Now.
    if post_delay(settings, manual=force):
        return None
    if not normalise_emoji_slots(settings.get("auto_emoji_slots")):
        # Pehli zaroorat par automatic fetch (throttled, fail = unicode).
        await fetch_auto_emoji_slots()
        settings = await load_settings()
    message_id = await run_cycle(
        settings, lambda: fetch_products(settings), GroupSender(settings), alert,
        save_state=lambda last: save_settings({"last_posted": last}),
        force=force, save_patch=save_settings)
    if message_id:
        info["last_post"] = f"{datetime.now(IST):%d %b %H:%M:%S} IST"
    return message_id


async def poster_loop():
    while True:
        try:
            settings = await load_settings()
            if not settings.get("enabled"):
                await asyncio.sleep(5)
                continue
            paused, _reason, paused_until, manual = safety_status(settings)
            if paused:
                # Safety pause: try hi nahi karna. Timed pause khatam
                # hone par automatic resume, manual par Resume button.
                wait = 30 if manual else min(
                    max(paused_until - time.time(), 0), 60)
                await asyncio.sleep(wait)
                continue
            remaining = post_delay(settings)
            if remaining:
                await asyncio.sleep(min(remaining, 60))
                continue
            await do_cycle()
            settings = await load_settings()
            if safety_status(settings)[0]:
                continue  # Recheck the persisted deadline at the top of the loop.
            remaining = post_delay(settings)
            if remaining:
                await asyncio.sleep(min(remaining, 60))
            else:
                # No timestamp after a skipped catalog or a storage failure.
                await asyncio.sleep(settings["interval_seconds"] + jitter(settings))
        except FloodWaitError as e:
            # Posting ke bahar ka flood (jaise entity fetch) - safety
            # state core pehle hi persist kar chuka hota hai jab send
            # fail hota hai; yahan sirf rukna hai.
            log.warning("FloodWait %ss", e.seconds)
            await asyncio.sleep(e.seconds)
        except Exception as e:
            log.exception("poster loop error")
            await alert(f"Poster error: {type(e).__name__}: {e}")
            await asyncio.sleep(30)


# ---------- control panel (companion bot) ----------

def _buttons(screen):
    return [[Button.inline(label, data.encode()) for label, data in row]
            for row in screen.buttons]


async def build_screen(name, settings, page=0, slot="", key=""):
    if name == "home":
        return panel_mod.home_screen(settings)
    if name == "muse":
        return panel_mod.muse_screen(settings)
    if name == "layout":
        return panel_mod.layout_screen(settings)
    if name == "item":
        return panel_mod.item_screen(settings, panel_state, key)
    if name == "interval":
        return panel_mod.interval_screen(settings)
    if name == "group":
        return panel_mod.group_screen(settings)
    if name == "footer":
        return panel_mod.footer_screen(settings)
    if name == "products":
        return panel_mod.products_screen(
            await catalog_cached(settings), settings, panel_state, page)
    if name == "selected":
        try:
            by_key = {p["key"]: p for p in await catalog_cached(settings)}
        except CatalogError:
            by_key = None
        return panel_mod.selected_screen(settings, panel_state, page, by_key)
    if name == "headlines":
        return panel_mod.headlines_screen(settings)
    if name == "logo_setup":
        return panel_mod.logo_setup_screen(settings)
    if name == "emojis":
        return panel_mod.emojis_screen(settings)
    if name == "emoji_slot":
        return panel_mod.emoji_slot_screen(settings, slot)
    if name == "brand_list":
        return panel_mod.brand_list_screen(settings, panel_state, page)
    if name == "brand":
        return panel_mod.brand_screen(settings, panel_state, key)
    if name == "status":
        try:
            items, _m, _h = select_products(
                await catalog_cached(settings), settings.get("selected"),
                include_sold_out=include_sold_out(settings))
            info["logo_sources"] = logo_counts_text(logo_source_counts(
                with_logos(items, settings), manual_logos(settings, items),
                settings.get("auto_logos", True) is not False))
        except Exception:
            pass  # status catalog ke bina bhi khulna chahiye
        return panel_mod.status_screen(settings, info)
    return panel_mod.home_screen(settings)


async def show_screen(chat_id, name, page=0, slot="", key="", edit_id=None):
    global panel_message_id
    settings = await load_settings()
    try:
        screen = await build_screen(name, settings, page, slot, key)
    except CatalogError as e:
        screen = panel_mod.Screen(
            f"❌ Live catalog nahi mila: {e}\nPurana price nahi dikhayenge.",
            [[("🔄 Dobara try", "home")]])
    if edit_id:
        try:
            msg = await control_bot.edit_message(
                chat_id, edit_id, screen.text, buttons=_buttons(screen))
            panel_message_id = msg.id
            return msg
        except Exception:
            pass  # edit fail (same content / purana message) -> naya bhejo
    msg = await control_bot.send_message(
        chat_id, screen.text, buttons=_buttons(screen))
    panel_message_id = msg.id
    return msg


async def send_preview(chat_id, test=False):
    """Preview / Send Test: exact list admin chat me. Group me kuch nahi
    jata aur list me buttons/URL kabhi nahi hote."""
    settings = await load_settings()
    if not normalise_emoji_slots(settings.get("auto_emoji_slots")):
        await fetch_auto_emoji_slots()
        settings = await load_settings()
    try:
        plan = build_plan(settings, await fetch_products(settings))
        info["logo_sources"] = logo_counts_text(plan.logo_counts)
    except Exception as e:
        await control_bot.send_message(chat_id, f"❌ Preview unavailable: {e}")
        return
    # Preview/Send Test safety pause me bhi chalte hain (group me kuch
    # nahi jata), lekin pause ki haalat saaf bata do. Preview me agla
    # rotating headline hi dikhta hai.
    intro = "🧪 Send Test" if test else "👁 Preview"
    intro += f" · {logo_counts_text(plan.logo_counts)}"
    selected = len(plan.items) + len(plan.hidden) + len(plan.missing)
    intro += f"\nShowing {len(plan.items)}/{selected} selected"
    if show_stock(settings):
        sold_out = sum(p["stock"] <= 0 for p in plan.items)
        intro += f" · {sold_out} sold out"
    if plan.hidden:
        intro += f"\nHidden by per-item settings: {len(plan.hidden)}"
    if plan.missing:
        source = "reseller API" if reseller_mode(settings) else "retail catalog"
        intro += f"\nMissing from {source}: {len(plan.missing)}. See Selected for details."
    intro += "\n📌 In Saved Messages, use /list or /list noprice, then tap Forward."
    if plan.headline:
        intro += f"\n🔥 Next headline: {plan.headline}"
    safety = safety_line(settings)
    if legacy_flood_wait(settings):
        intro += f"\n{safety}"
    elif safety:
        intro += (f"\n{safety}\nThis preview is private. "
                  "Group posting is paused.")
    await control_bot.send_message(chat_id, intro)
    await send_plan(control_bot, chat_id, plan)


async def setup_logos(chat_id):
    if _logo_lock.locked():
        await control_bot.send_message(chat_id, "Logo sync chal raha hai.")
        return
    async with _logo_lock:
        await control_bot.send_message(chat_id, "🏷 Telegram logo pack check kar raha hoon…")
        try:
            me = await control_bot.get_me()
            entries, name = await sync_pack(CONTROL_BOT_TOKEN, ADMIN_ID, me.username)
            # Read again after the network operations so a stock toggle isn't lost.
            slots = display_slots(await load_settings())
            slots["_brand_pack"] = entries
            await save_settings({"emoji_slots": slots, "auto_logos": True})
            missing = [slug for slug in PACK_EMOJIS if slug not in entries]
            if missing:
                message = (f"⚠️ {len(entries)}/{len(PACK_EMOJIS)} logos saved. "
                           f"Pending: {', '.join(missing)}.\n"
                           "Thodi der baad Create / sync public pack dobara tap karo.")
            else:
                message = (f"✅ {len(entries)}/{len(PACK_EMOJIS)} logos saved. Auto Logos ON.\n"
                           "Saved Messages mein /preview bhejo.")
            message += f"\nhttps://t.me/addemoji/{name}"
        except PackError as exc:
            message = str(exc)
        except Exception as exc:
            log.warning("Logo sync failed (%s)", type(exc).__name__)
            message = "Logo sync complete nahi hua. Thodi der baad dobara sync karo."
        await control_bot.send_message(chat_id, message, link_preview=False)


# At most one small, normalized image is retained for the single admin.
_muse_pending = {}


async def save_muse(entry):
    slots = display_slots(await load_settings())
    slots["_muse_logo"] = entry
    await save_settings({"emoji_slots": slots})


async def stage_muse(event):
    media = event.message.file
    if (not media or media.mime_type not in ("image/jpeg", "image/png")
            or not media.size or media.size > 5 * 1024 * 1024):
        await event.reply("PNG/JPG logo bhejo, maximum 5 MB. Cancel ke liye /cancel.")
        return
    try:
        raw = await event.message.download_media(file=bytes)
        png = await asyncio.to_thread(prepare_muse_png, raw)
    except PackError as exc:
        await event.reply(str(exc))
        return
    except Exception:
        await event.reply("Image load nahi hui. Dobara bhejo ya /cancel karo.")
        return
    if panel_state.prompt != "muse_image":
        return
    panel_state.prompt = ""
    _muse_pending.clear()
    code = secrets.token_hex(8)
    _muse_pending[code] = png
    asyncio.get_running_loop().call_later(300, _muse_pending.pop, code, None)
    await event.reply(
        "Isi image se ek alag PUBLIC Telegram emoji pack banega. "
        "Logo aur pack link share ho sakte hain. Sirf apni ya permitted image "
        "confirm karo. Reset se pack delete nahi hoga. Confirmation 5 min tak valid hai.",
        buttons=[[Button.inline("✅ Publish & set MUSE logo", f"muse_publish:{code}".encode())],
                 [Button.inline("Cancel", b"muse")]])


async def confirm_muse(event, code):
    png = _muse_pending.pop(code, None)
    if not png:
        await event.answer("Confirmation expire ho gayi. Image dobara bhejo.", alert=True)
        return
    await event.answer("MUSE logo bana raha hoon…")
    try:
        me = await control_bot.get_me()
        entry, name = await publish_muse_logo(CONTROL_BOT_TOKEN, ADMIN_ID, me.username, png)
        await save_muse(entry)
        message = f"✅ MUSE AI logo saved. https://t.me/addemoji/{name}"
    except PackError as exc:
        message = str(exc)
    except Exception as exc:
        log.warning("MUSE logo setup failed (%s)", type(exc).__name__)
        message = "Logo setup complete nahi hua. Wahi image dobara bhejo."
    await control_bot.send_message(event.chat_id, message, link_preview=False)
    await show_screen(event.chat_id, "muse", edit_id=event.message_id)


async def on_design(event, data):
    """Edit only the private panel. Apply changes the design, never sends a post."""
    if event.chat_id != ADMIN_ID:
        await event.answer("Open the private panel to preview messages.", alert=True)
        return
    action, _, code = data.partition(":")
    settings = await load_settings()
    active = Design.current(settings)
    words = action == "words"
    draft = active if data in ("design", "words") else Design.parse(code)
    if data in ("design", "words") and active.wording == "plain":
        draft = replace(active, wording="match")
    if not draft:
        await event.answer("Select a message again.", alert=True)
        return
    applying = action == "apply_design"
    if not applying:
        hint = "Rotate changes the text after each regular post." if draft.rotates else "Tap Apply to save changes."
        await event.answer(f"Preview · {draft.label}\n{hint}")
    try:
        # A fresh catalog on open and Apply. Nearby style taps can reuse it.
        products = await fetch_products(settings) if applying or not code else await catalog_cached(settings)
        plan = build_plan({**settings, **draft.patch(settings)}, products)
    except (SkipCycle, CatalogError) as error:
        plan = None
        reason = str(error) if isinstance(error, SkipCycle) else "Catalog unavailable. Please retry."
        if applying:
            await event.answer("Changes were not saved.", alert=True)
    if applying and plan:
        await save_settings(draft.patch(settings))
        await event.answer("✅ Saved · " + draft.label)
        return await show_screen(event.chat_id, "home", edit_id=event.message_id)

    rows = panel_mod.design_buttons(draft, active, valid=bool(plan), words=words)
    text = plan.text if plan else f"🎨 {draft.label}\n\n{reason}"
    await edit_private_preview(event, plan, text, rows)


async def edit_private_preview(event, plan, text, rows):
    buttons = _buttons(panel_mod.Screen(text, rows))
    premium = bool(plan) and await user_is_premium()
    for custom in ([True, False] if premium else [False]):
        entities = to_telethon_entities(plan.entities, custom) if plan else []
        try:
            return await control_bot.edit_message(
                event.chat_id, event.message_id, text, parse_mode=None,
                link_preview=False, formatting_entities=entities, buttons=buttons)
        except MessageNotModifiedError:
            return
        except DocumentInvalidError:
            # The control bot may lack permission for a custom emoji.
            if not custom:
                raise


async def on_reseller(event, data):
    """Preview a live reseller list before switching the regular catalog."""
    if event.chat_id != ADMIN_ID:
        await event.answer("Open the private control panel.", alert=True)
        return
    settings = await load_settings()
    slots = display_slots(settings)
    slots["_reseller"] = data != "reseller_off"
    if data == "reseller_off":
        await save_settings({"emoji_slots": slots})
        await event.answer("Retail pricing restored.")
        return await show_screen(event.chat_id, "home", edit_id=event.message_id)

    draft = {**settings, "emoji_slots": slots}
    try:
        products = await fetch_products(draft)
    except CatalogError as exc:
        await event.answer(str(exc)[:190], alert=True)
        return
    if data == "reseller_enable":
        await save_settings({"emoji_slots": slots})
        notice = "Reseller API enabled."
        if not show_prices(draft):
            notice += " Turn Prices ON to display amounts."
        await event.answer(notice)
        return await show_screen(event.chat_id, "home", edit_id=event.message_id)

    try:
        plan = build_plan(draft, products)
    except SkipCycle:
        plan = None
    text = plan.text if plan else (
        f"🤝 Sell for Resellers\n{len(products)} API products. No list to preview yet. "
        "Enable this catalog and open Select products to choose items.")
    hint = "Private preview. Only API-listed items will be posted."
    if plan and plan.missing:
        hint += f" {len(plan.missing)} selected items unavailable."
    if not show_prices(draft):
        hint += " Prices are hidden."
    await event.answer(hint, alert=not show_prices(draft) or bool(plan and plan.missing))
    rows = [[("✅ Enable reseller mode", "reseller_enable")],
            [("⬅️ Back without saving", "home")]]
    await edit_private_preview(event, plan, text, rows)


async def on_panel_callback(event):
    if not is_admin(event.sender_id, ADMIN_ID):
        await event.answer("Ye panel sirf owner ke liye hai.", alert=True)
        return
    data = event.data.decode(errors="ignore")
    if stars_panel is not None:
        if data.startswith("stars:"):
            if event.chat_id == ADMIN_ID:
                _muse_pending.clear()
            await stars_panel.handle(event, data[6:], panel_state)
            return
        if event.chat_id == ADMIN_ID and data != "noop":
            stars_panel.cancel()
    if data.startswith(("muse_publish:", "prompt:muse_")) and event.chat_id != ADMIN_ID:
        await event.answer("Control bot ke private chat mein logo set karo.", alert=True)
        return
    if data.startswith("muse_publish:"):
        await confirm_muse(event, data.split(":", 1)[1])
        return
    if data != "noop":
        panel_state.prompt = ""
        _muse_pending.clear()
    if data in ("design", "words") or data.startswith(("design:", "words:", "apply_design:")):
        return await on_design(event, data)
    if data in ("reseller_preview", "reseller_enable", "reseller_off"):
        return await on_reseller(event, data)
    # Rapid product taps must each read the result of the previous change.
    async with _panel_settings_lock:
        settings = await load_settings()
        transition = apply_callback(data, settings, panel_state)
        if transition.patch:
            await save_settings(transition.patch)
    await event.answer(transition.notice or None)
    if transition.prompt:
        panel_state.prompt = transition.prompt
        await control_bot.send_message(event.chat_id, prompt_text(transition.prompt))
        return
    if transition.action == "post_now":
        await control_bot.send_message(event.chat_id, await post_now())
    elif transition.action in ("preview", "send_test"):
        await send_preview(event.chat_id, test=transition.action == "send_test")
    elif transition.action == "create_logos":
        await setup_logos(event.chat_id)
    elif transition.action == "auto_emojis":
        slots = await fetch_auto_emoji_slots(force=True)
        await control_bot.send_message(
            event.chat_id,
            f"🔄 Auto premium emojis: {len(slots)}/{len(SLOT_MATCH)} slots "
            "packs se mil gaye, cache ho gaye. Manual override wale slots "
            "waise hi rahenge."
            if slots else
            "⚠️ Auto premium emojis nahi mile (pack/Premium check karo) — "
            "unicode emoji fallback chalega, poster rukega nahi.")
    if transition.screen:
        await show_screen(event.chat_id, transition.screen,
                          page=transition.page, slot=transition.slot,
                          key=transition.key, edit_id=event.message_id)


async def on_panel_message(event):
    if not is_admin(event.sender_id, ADMIN_ID):
        return  # non-admin bilkul ignore
    text = (event.raw_text or "").strip()
    if text.lower() in ("/start", "/panel", "/menu", "/cancel"):
        if stars_panel is not None and event.chat_id == ADMIN_ID:
            stars_panel.cancel()
        _muse_pending.clear()
        panel_state.prompt = ""
        await show_screen(event.chat_id, "home")
        return
    prompt = panel_state.prompt
    if not prompt:
        await event.reply("Panel kholne ke liye /panel bhejo. "
                          "Saara control buttons se hoga.")
        return
    if prompt == "stars_group" and stars_panel is not None:
        await stars_panel.handle(event, "save", panel_state, text=text)
        return
    if prompt in ("muse_emoji", "muse_image"):
        if event.chat_id != ADMIN_ID:
            return
        if prompt == "muse_image":
            await stage_muse(event)
            return
        entry = extract_custom_emoji(event.raw_text or "", event.message.entities)
        if not entry:
            await event.reply("Telegram custom emoji bhejo. Image ke liye /panel → MUSE AI logo → PNG / JPG upload.")
            return
        await save_muse(entry)
        panel_state.prompt = ""
        await event.reply("✅ MUSE AI custom emoji saved.")
        await show_screen(event.chat_id, "muse")
        return
    settings = await load_settings()
    # Premium emoji prompts: message entities se document_id capture karo.
    if prompt.startswith(("emoji:", "brand:")):
        entry = extract_custom_emoji(event.raw_text or "",
                                     event.message.entities)
        if not entry:
            await event.reply("❌ Premium emoji nahi mila. Apne Telegram "
                              "Premium account se premium emoji wala message "
                              "bhejo (normal unicode emoji se nahi chalega).")
            return
        if prompt.startswith("emoji:"):
            slot = prompt[6:]
            slots = display_slots(settings)
            slots[slot] = entry
            await save_settings({"emoji_slots": slots})
            panel_state.prompt = ""
            await event.reply(f"⭐ {slot} premium emoji set ✅")
            await show_screen(event.chat_id, "emojis")
        else:
            key = panel_state.resolve(prompt[6:])
            brands = normalise_brand_emojis(settings.get("brand_emojis"))
            if key:
                brands[key] = entry
                await save_settings({"brand_emojis": brands})
            panel_state.prompt = ""
            await event.reply(f"🏷 {key} ka brand emoji set ✅")
            await show_screen(event.chat_id, "brand_list")
        return
    transition = apply_prompt(prompt, text, settings, panel_state)
    panel_state.prompt = ""
    if transition.patch:
        await save_settings(transition.patch)
    if transition.notice:
        await event.reply(transition.notice)
    if transition.screen:
        await show_screen(event.chat_id, transition.screen, key=transition.key)


# ---------- Saved Messages backup commands (user client) ----------

async def saved_list(message, *, no_price=False, reseller=False):
    """Turn the owner's plain /list message into a manually shareable list."""
    if message.fwd_from or message.media:
        return
    try:
        settings = await load_settings()
        if no_price or reseller:
            slots = display_slots(settings)
            if no_price:
                slots["_show_prices"] = False
            if reseller:
                slots["_reseller"] = True
            settings = {**settings, "emoji_slots": slots}
        plan = build_plan(settings, await fetch_products(settings))
    except SkipCycle as exc:
        await message.edit(f"❌ {exc}", parse_mode=None, link_preview=False)
        return
    except CatalogError as exc:
        await message.edit(f"❌ Live list unavailable. {exc}", parse_mode=None, link_preview=False)
        return
    except Exception as exc:
        log.warning("Saved list unavailable (%s)", type(exc).__name__)
        await message.edit("❌ Live list unavailable. Try /list again later.",
                           parse_mode=None, link_preview=False)
        return

    premium = await user_is_premium()
    entities = to_telethon_entities(plan.entities, premium)
    try:
        await message.edit(plan.text, parse_mode=None, link_preview=False,
                           formatting_entities=entities)
    except DocumentInvalidError:
        if not any(isinstance(e, MessageEntityCustomEmoji) for e in entities):
            raise
        await message.edit(plan.text, parse_mode=None, link_preview=False,
                           formatting_entities=to_telethon_entities(plan.entities, False))


async def on_saved_command(event):
    text = (event.raw_text or "").strip()
    if not text.startswith("/"):
        return
    parts = text.split(maxsplit=1)
    cmd = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""
    if cmd == "/list" and arg.lower() in ("", "noprice", "reseller"):
        try:
            await saved_list(event.message, no_price=arg.lower() == "noprice",
                             reseller=arg.lower() == "reseller")
        except FloodWaitError as exc:
            log.warning("Saved list edit FloodWait %ss", exc.seconds)
            if control_bot is not None and ADMIN_ID:
                await alert(f"Saved Messages edit FloodWait {exc.seconds}s.")
        except Exception as exc:
            log.warning("Saved list edit failed (%s)", type(exc).__name__)
            if control_bot is not None and ADMIN_ID:
                await alert(f"Could not edit /list in Saved Messages ({type(exc).__name__}).")
        return
    try:
        if cmd == "/on":
            await save_settings({"enabled": True})
            await event.reply("Poster ON ▶️ (panel se bhi control hota hai)")
        elif cmd == "/off":
            await save_settings({"enabled": False})
            await event.reply("Poster OFF ⏹")
        elif cmd == "/resume":
            transition = apply_callback("resume_safety", await load_settings(), panel_state)
            if transition.patch:
                await save_settings(transition.patch)
            await event.reply(transition.notice)
        elif cmd == "/postnow":
            await event.reply(await post_now())
        elif cmd in ("/preview", "/test", "/catalog"):
            settings = await load_settings()
            plan = build_plan(settings, await fetch_products(settings))
            await event.reply("👁 Group preview without buttons or links")
            await send_plan(user_client, "me", plan)
        elif cmd == "/status":
            settings = await load_settings()
            screen = panel_mod.status_screen(settings, info)
            await event.reply(screen.text)
        elif cmd == "/setemoji" and arg:
            slot = arg.split()[0].lower().replace("-", "_")
            entry = extract_custom_emoji(event.raw_text or "",
                                         event.message.entities)
            if slot not in EMOJI_SLOTS or not entry:
                await event.reply("Use: /setemoji <slot> <premium emoji>\n"
                                  f"Slots: {', '.join(EMOJI_SLOTS)}")
                return
            settings = await load_settings()
            slots = display_slots(settings)
            slots[slot] = entry
            await save_settings({"emoji_slots": slots})
            await event.reply(f"⭐ {slot} premium emoji set ✅")
        elif cmd == "/setbrandemoji" and arg:
            key = arg.split()[0]
            entry = extract_custom_emoji(event.raw_text or "",
                                         event.message.entities)
            if not entry:
                await event.reply("Use: /setbrandemoji <product_key> <premium emoji>")
                return
            settings = await load_settings()
            brands = normalise_brand_emojis(settings.get("brand_emojis"))
            brands[key] = entry
            await save_settings({"brand_emojis": brands})
            await event.reply(f"🏷 {key} ka brand emoji set ✅")
        elif cmd == "/autoemojis":
            slots = await fetch_auto_emoji_slots(force=True)
            await event.reply(
                f"🔄 Auto premium emojis: {len(slots)}/{len(SLOT_MATCH)} "
                "slots cache ho gaye." if slots else
                "⚠️ Auto premium emojis nahi mile — unicode fallback chalega.")
        elif cmd == "/help":
            await event.reply(
                "Open /panel in the control bot.\n"
                "/list — create a live list for forwarding.\n"
                "/list noprice — hide prices for this copy only.\n"
                "/list reseller — use the reseller catalog for this copy.\n"
                "Saved Messages backup: /on /off /postnow "
                "/preview /test /status /resume (clear a manual pause)\n"
                "/setemoji <slot> <premium emoji>\n"
                "/setbrandemoji <key> <premium emoji>")
    except FloodWaitError as e:
        await event.reply(f"⏳ FloodWait {e.seconds}s")
    except Exception as e:
        await event.reply(f"❌ Error: {type(e).__name__}: {e}")


# ---------- health + main ----------

async def _health(reader, writer):
    try:
        await reader.read(1024)
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
        await writer.drain()
    finally:
        writer.close()


async def main():
    global http
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    # Enter once, before any background task can make a Supabase request.
    async with httpx.AsyncClient(timeout=20) as http:
        await run_bot()


async def run_bot():
    global user_client, control_bot, stars_panel
    user_client = TelegramClient(
        StringSession(SESSION_STRING), API_ID, API_HASH, device_model="Premium Userbot",
        # Disable automatic RPC retries and flood sleeps on the paying client.
        request_retries=0, flood_sleep_threshold=0, raise_last_call_error=True,
    )
    await user_client.connect()
    if not await user_client.is_user_authorized():
        raise SystemExit("SESSION_STRING authorized nahi hai. "
                         "generate_session.py se naya banao.")
    me = await user_client.get_me()
    _premium.update(value=bool(getattr(me, "premium", False)), at=time.monotonic())
    log.info("user client ready (premium=%s)", _premium["value"])
    user_client.add_event_handler(
        on_saved_command, events.NewMessage(chats="me", outgoing=True))

    if CONTROL_BOT_TOKEN and ADMIN_ID:
        control_bot = TelegramClient(StringSession(), API_ID, API_HASH)
        await control_bot.start(bot_token=CONTROL_BOT_TOKEN)
        stars_panel = StarsPanel(user_client, control_bot, ADMIN_ID, load_settings,
                                 save_settings, fetch_products, to_telethon_entities)
        control_bot.add_event_handler(on_panel_callback, events.CallbackQuery())
        control_bot.add_event_handler(on_panel_message, events.NewMessage())
        log.info("control panel bot ready (admin only)")
        await alert("🎛️ Userbot chal gaya. Panel kholne ke liye /panel bhejo.")
    else:
        log.warning("CONTROL_BOT_TOKEN/ADMIN_ID set nahi hai - inline panel band hai, "
                    "Saved Messages commands chalenge.")
    server = await asyncio.start_server(_health, "0.0.0.0", PORT)
    async with server:
        tasks = [poster_loop(), fetch_auto_emoji_slots(),
                 user_client.run_until_disconnected()]
        if control_bot is not None:
            tasks.append(control_bot.run_until_disconnected())
        await asyncio.gather(*tasks)


if __name__ == "__main__":
    asyncio.run(main())
