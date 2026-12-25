"""Single-use private approvals for one Telegram Stars supergroup."""
import asyncio
import logging
import re
import secrets
import time
from dataclasses import dataclass
from decimal import Decimal

from telethon import Button, functions, types, utils
from telethon.errors import FloodWaitError, SlowModeWaitError

from core import SkipCycle, build_plan, safety_status
from logos import display_slots

log = logging.getLogger(__name__)
TTL = 120


class StopPost(Exception):
    """Safe, non-sensitive explanation for the admin."""


def saved_group(settings):
    value = display_slots(settings).get("_stars_group")
    return value if isinstance(value, dict) else {}


def check_regular_group(entity, settings):
    """The ordinary poster must never use the manually approved destination."""
    if (getattr(entity, "send_paid_messages_stars", None)
            or (isinstance(entity, types.Channel)
                and str(entity.id) == saved_group(settings).get("id"))):
        raise StopPost("Is group ke liye ⭐ Stars group se manual approval chahiye.")


def _check_group(chat):
    if (not isinstance(chat, types.Channel) or not chat.megagroup
            or chat.broadcast or chat.monoforum or chat.left):
        raise StopPost("Paid supergroup select karo jisme posting account pehle se member ho.")


async def resolve_group(client, text):
    """Resolve once. Never join a group or retain its invite link."""
    target = re.sub(r"^(?:https?://)?(?:www\.)?t\.me/", "", text.strip(),
                    flags=re.I).rstrip("/")
    if re.fullmatch(r"(?:\+|joinchat/)[\w-]+", target):
        invite = await client(functions.messages.CheckChatInviteRequest(
            target.removeprefix("+").removeprefix("joinchat/")))
        if not isinstance(invite, types.ChatInviteAlready):
            raise StopPost("Pehle Telegram mein posting account se group join karo.")
        chat = invite.chat
    elif re.fullmatch(r"-100[0-9]{1,16}", target):
        try:
            chat = await client.get_entity(int(target))
        except ValueError:
            # StringSession does not persist entity access hashes between restarts.
            chat = None
            async for dialog in client.iter_dialogs():
                if dialog.id == int(target):
                    chat = dialog.entity
                    break
    elif re.fullmatch(r"@?[a-zA-Z][a-zA-Z0-9_]{3,31}", target):
        chat = await client.get_entity("@" + target.lstrip("@"))
    else:
        raise StopPost("Group ka @username, t.me link ya -100 wala group ID bhejo.")
    _check_group(chat)
    if chat.access_hash is None or chat.min:
        raise StopPost("Group details nahi mili. Group ka username ya link try karo.")
    return {"id": str(chat.id), "hash": str(chat.access_hash)}


@dataclass(frozen=True)
class Quote:
    group_id: int
    access_hash: int
    title: str
    username: str
    fee: int
    balance: Decimal

    @property
    def summary(self):
        public = f" · @{self.username}" if self.username else ""
        group_id = utils.get_peer_id(types.PeerChannel(self.group_id))
        remaining = self.balance - self.fee
        after = (f"Post ke baad lagbhag {remaining:f} ⭐" if remaining >= 0
                 else f"Balance kam hai. {-remaining:f} ⭐ aur chahiye.")
        return (f"{self.title}{public}\nGroup ID {group_id}\n"
                f"1 post ki fee • {self.fee} ⭐\nBalance • {self.balance:f} ⭐\n{after}")


async def quote(client, target):
    if not target:
        raise StopPost("Pehle Stars group add karo.")
    cid, access = int(target["id"]), int(target["hash"])
    result = await client(functions.channels.GetFullChannelRequest(
        types.InputChannel(cid, access)))
    full = result.full_chat
    chat = next((c for c in result.chats if c.id == cid), None)
    _check_group(chat)
    if full.id != cid:
        raise StopPost("Group verify nahi hua. Dobara add karo.")
    # Only full info reflects exemptions for this specific posting account.
    fee = getattr(full, "send_paid_messages_stars", None)
    if type(fee) is not int or fee < 0:
        raise StopPost("Is group ki Stars fee confirm nahi hui. Koi test post nahi bheji.")
    status = await client(functions.payments.GetStarsStatusRequest(types.InputPeerSelf()))
    if not isinstance(status.balance, types.StarsAmount):
        raise StopPost("Stars balance verify nahi hua.")
    balance = (Decimal(status.balance.amount) + Decimal(status.balance.nanos) / 10**9).normalize()
    title = " ".join(chat.title.split())
    return Quote(cid, access, title, chat.username or "", fee, balance)


@dataclass(frozen=True)
class Approval:
    nonce: str
    message_id: int
    expires: float
    terms: Quote
    text: str
    entities: tuple
    products: tuple
    random_id: int


def confirmation_matches(old, new):
    return (old.group_id, old.access_hash, old.title, old.username, old.fee) == (
        new.group_id, new.access_hash, new.title, new.username, new.fee)


def receipt(result, request):
    """Only attribute a charge to this specific outgoing message."""
    updates = getattr(result, "updates", ())
    mid = next((u.id for u in updates if isinstance(u, types.UpdateMessageID)
                and u.random_id == request.random_id), None)
    if isinstance(result, types.UpdateShortSentMessage):
        mid = result.id
    for update in updates:
        if not isinstance(update, types.UpdateNewChannelMessage):
            continue
        msg = update.message
        if (getattr(msg.peer_id, "channel_id", None) == request.peer.channel_id
                and msg.out and (msg.id == mid if mid else msg.message == request.message)):
            return msg.id, getattr(msg, "paid_message_stars", None)
    return mid, None


def button(label, data):
    return Button.inline(label, ("stars:" + data).encode())


class StarsPanel:
    """Only reached from the admin's private control bot. No scheduled entry point."""

    def __init__(self, client, control, admin, load, save, fetch, entities):
        self.client, self.control, self.admin = client, control, admin
        self.load, self.save, self.fetch, self.entities = load, save, fetch, entities
        self.pending = None
        self.lock = asyncio.Lock()
        self.generation = 0

    def cancel(self):
        self.pending = None
        self.generation += 1

    async def tell(self, text, **kwargs):
        return await self.control.send_message(self.admin, text, parse_mode=None,
                                               link_preview=False, **kwargs)

    async def menu(self, settings, terms=None):
        target = saved_group(settings)
        rows = []
        if target:
            rows.append([button("👁 Fee + preview", "preview"), button("🔄 Fee", "menu")])
            rows.append([button("✏️ Change group", "set"), button("Remove", "remove")])
        else:
            rows.append([button("➕ Add Stars group", "set")])
        rows.append([Button.inline("⬅️ Panel", b"home")])
        try:
            summary = (terms or await quote(self.client, target)).summary if target else "Group set nahi hai."
        except Exception as exc:
            summary = str(exc) if isinstance(exc, StopPost) else "Fee check fail. Refresh ya change karo."
        await self.tell(f"⭐ Stars group · Manual only\n{summary}\n\n"
                        "Auto-post OFF. Har post ka alag confirmation zaroori hai.",
                        buttons=rows)

    async def plan(self, settings, premium):
        if safety_status(settings)[0]:
            raise StopPost("Safety pause active hai. Koi paid post nahi bheji.")
        plan = build_plan(settings, await self.fetch(settings))
        # Hidden prices and inventory still matter when approving a paid post.
        products = tuple((row["key"], row["usd"], row["stock"]) for row in plan.items)
        return plan.text, tuple(self.entities(plan.entities, premium)), products

    async def preview(self, settings, premium):
        version = self.generation
        terms = await quote(self.client, saved_group(settings))
        if terms.balance < terms.fee:
            raise StopPost(terms.summary)
        text, entities, products = await self.plan(settings, premium)
        preview = await self.tell(text, formatting_entities=list(entities))
        if self.generation != version:
            return
        code = secrets.token_hex(12)
        prompt = await self.tell(
            f"⭐ Ek post confirm karein?\n{terms.summary}\n\n"
            "Sirf upar wala message ek baar jayega. Approval 2 minutes tak valid hai.",
            reply_to=preview.id,
            buttons=[[button(f"✅ Confirm · 1 post · {terms.fee} ⭐", "yes:" + code)],
                     [button("❌ Cancel", "no:" + code)]])
        if self.generation == version:
            self.pending = Approval(code, prompt.id, time.monotonic() + TTL, terms,
                                    text, entities, products, secrets.randbits(63) or 1)

    async def confirm(self, draft, version, premium):
        settings = await self.load()
        text, entities, products = await self.plan(settings, premium)
        if text != draft.text or entities != draft.entities or products != draft.products:
            raise StopPost("Post, price ya stock badal gaya. Naya preview dekho.")
        live = await quote(self.client, saved_group(settings))
        if not confirmation_matches(draft.terms, live):
            raise StopPost("Group ya fee badal gayi. Naya preview dekho.\n" + live.summary)
        if live.balance < live.fee:
            raise StopPost(live.summary)
        if time.monotonic() >= draft.expires or version != self.generation:
            raise StopPost("Confirmation expire ya cancel ho gaya.")
        # This is the only application call that can authorize a Stars charge.
        # No high-level splitting, fallback, edit, deletion or automatic resend.
        request = functions.messages.SendMessageRequest(
            peer=types.InputPeerChannel(live.group_id, live.access_hash),
            message=draft.text, entities=list(draft.entities), no_webpage=True,
            random_id=draft.random_id, allow_paid_stars=live.fee or None)
        unknown = ("⚠️ Telegram se post ya charge ka final status nahi mila. "
                   "Dobara post karne se pehle group aur Stars history check karo.")
        try:
            result = await self.client(request)
            mid, charged = receipt(result, request)
            if not mid:
                return unknown
            if charged is None:
                # Short acknowledgements may omit the price. Read only the exact
                # message we just sent. A failed read must never resend a post.
                try:
                    sent = await self.client.get_messages(request.peer, ids=mid)
                    if sent and sent.id == mid and sent.out and sent.peer_id.channel_id == live.group_id:
                        charged = sent.paid_message_stars
                except Exception:
                    pass
            amount = (f"Actual cost • {charged} ⭐" if charged is not None else
                      f"Approved limit • {live.fee} ⭐. Actual cost Stars history mein check karo.")
            return f"✅ 1 post sent · ID {mid}\n{amount}"
        except (FloodWaitError, SlowModeWaitError) as exc:
            return f"Telegram ne {exc.seconds}s wait bola. Auto-retry nahi hoga."
        except Exception as exc:
            error = str(exc).upper()
            if "ALLOW_PAYMENT_REQUIRED" in error or "BALANCE_TOO_LOW" in error:
                return "Telegram ne payment reject ki. Fee aur balance dobara check karo."
            log.warning("Stars send status unknown (%s)", type(exc).__name__)
            return unknown

    async def handle(self, event, action, state, text=None):
        if event.sender_id != self.admin or event.chat_id != self.admin:
            if text is None:
                await event.answer("Sirf owner ke private chat mein.", alert=True)
            return
        if self.lock.locked():
            if text is None:
                await event.answer("Pehli request process ho rahi hai.")
            return
        async with self.lock:
            draft = self.pending
            deciding = action.startswith(("yes:", "no:"))
            if deciding and (not draft or action.split(":", 1)[1] != draft.nonce
                             or event.message_id != draft.message_id
                             or time.monotonic() >= draft.expires):
                await event.answer("Purana ya used confirmation. Naya preview lo.", alert=True)
                return
            # Consume before the first await. Replayed taps and restarts fail closed.
            self.cancel()
            version = self.generation
            state.prompt = ""
            if text is None:
                await event.answer()
            if deciding:
                try:
                    await self.control.edit_message(self.admin, draft.message_id,
                        "⏳ Fee verify ho rahi hai…" if action.startswith("yes:") else "Post cancelled.",
                        buttons=None)
                except Exception:
                    pass  # Token is already invalid even if Telegram won't edit the UI.
            try:
                if action not in ("remove", "set") and not action.startswith("no:"):
                    me = await self.client.get_me()
                    if me.id != self.admin:
                        raise StopPost("Stars panel ke liye posting account aur ADMIN_ID same hone chahiye.")
                if action.startswith("yes:"):
                    result = await self.confirm(draft, version, bool(me.premium))
                elif action.startswith("no:"):
                    result = "Cancelled. Koi post nahi gayi."
                elif action == "set":
                    state.prompt = "stars_group"
                    return await self.tell("Joined Stars group ka @username, t.me link ya -100 ID bhejo. "
                                           "Sirf fee check hogi. Cancel ke liye /cancel.")
                else:
                    settings = await self.load()
                    if action == "preview":
                        return await self.preview(settings, bool(me.premium))
                    if action == "menu":
                        return await self.menu(settings)
                    slots = display_slots(settings)
                    terms = None
                    if action == "save" and text:
                        target = await resolve_group(self.client, text)
                        terms = await quote(self.client, target)
                        slots["_stars_group"] = target
                    elif action == "remove":
                        slots.pop("_stars_group", None)
                    else:
                        return
                    await self.save({"emoji_slots": slots})
                    settings.update(emoji_slots=slots)
                    return await self.menu(settings, terms)
            except (StopPost, SkipCycle) as exc:
                result = str(exc)
            except Exception as exc:
                log.warning("Stars check failed (%s)", type(exc).__name__)
                result = "Group, fee ya preview verify nahi hua. Group membership aur settings check karo."
            await self.tell(result, buttons=[[button("⭐ Stars group", "menu")]])
