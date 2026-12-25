"""Use real MTProto request classes, with no network, account or Stars."""
import asyncio
import os
import unittest
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from telethon import TelegramClient, functions, types

from catalog import parse_catalog
from core import merge_settings
from panel import PanelState
from stars import StarsPanel, StopPost, check_regular_group, quote, resolve_group, saved_group

with patch.dict(os.environ, {
    "API_ID": "1", "API_HASH": "test", "SESSION_STRING": "test",
    "SUPABASE_URL": "https://db.invalid", "SUPABASE_KEY": "test",
    "CONTROL_BOT_TOKEN": "test", "ADMIN_ID": "123",
}):
    import bot


def group():
    return types.Channel(id=777, access_hash=42, title="Test Group",
                         username="testgroup", megagroup=True,
                         send_paid_messages_stars=12, photo=types.ChatPhotoEmpty(), date=None)


class FakeTelegram:
    def __init__(self):
        self.chat = group()
        self.price = 5
        self.balance = 19
        self.sent = []
        self.fail_send = False
        self.user_id = 123

    async def get_entity(self, target):
        return self.chat

    async def get_me(self):
        return NS(id=self.user_id, premium=True)

    async def __call__(self, request):
        bytes(request)  # serialize with the pinned Telethon layer
        if isinstance(request, functions.channels.GetFullChannelRequest):
            return NS(chats=[self.chat], full_chat=NS(id=self.chat.id,
                                                     send_paid_messages_stars=self.price))
        if isinstance(request, functions.payments.GetStarsStatusRequest):
            assert isinstance(request.peer, types.InputPeerSelf)
            return NS(balance=types.StarsAmount(self.balance, 250000000))
        if isinstance(request, functions.messages.SendMessageRequest):
            self.sent.append(request)
            await asyncio.sleep(0)
            if self.fail_send:
                raise TimeoutError
            msg = types.Message(id=67, peer_id=types.PeerChannel(777), out=True,
                                message=request.message, paid_message_stars=self.price)
            return NS(updates=[types.UpdateMessageID(67, request.random_id),
                               types.UpdateNewChannelMessage(msg, 1, 1)])
        raise AssertionError(type(request))


class StarsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = FakeTelegram()
        self.state = PanelState()
        self.messages = []
        self.settings = merge_settings({
            "enabled": False, "group_target": "@ordinary",
            "selected": ["p"], "emoji_slots": {
                "_layout": "spaced", "_stars_group": {"id": "777", "hash": "42"},
            }})
        self.items = parse_catalog({"ok": True, "products": [
            {"name": "Product", "key": "p", "stock": 8, "usd": 2}]})

        async def save(patch):
            self.settings.update(patch)

        async def tell(admin, text, **kwargs):
            self.assertEqual(admin, 123)
            if "buttons" in kwargs:
                bytes(TelegramClient.build_reply_markup(kwargs["buttons"]))
            self.messages.append((text, kwargs))
            return NS(id=len(self.messages))

        control = NS(send_message=tell, edit_message=AsyncMock())
        self.panel = StarsPanel(self.client, control, 123,
                                AsyncMock(return_value=self.settings), save,
                                AsyncMock(return_value=self.items), bot.to_telethon_entities)

    async def tap(self, action, sender=123, chat=123, mid=2, text=None):
        event = NS(sender_id=sender, chat_id=chat, message_id=mid, answer=AsyncMock())
        await self.panel.handle(event, action, self.state, text=text)
        return event

    async def prepare(self):
        await self.tap("preview")
        draft = self.panel.pending
        self.assertIsNotNone(draft, self.messages)
        return "yes:" + draft.nonce, draft.message_id

    async def test_add_and_remove_leave_regular_settings_untouched(self):
        await self.tap("remove")
        self.assertFalse(saved_group(self.settings))
        await self.tap("set")
        self.assertEqual(self.state.prompt, "stars_group")
        await self.tap("save", text="https://t.me/testgroup")
        self.assertEqual(saved_group(self.settings), {"id": "777", "hash": "42"})
        self.assertEqual(self.settings["group_target"], "@ordinary")
        self.assertEqual(self.settings["emoji_slots"]["_layout"], "spaced")
        self.assertFalse(self.settings["enabled"])
        self.assertFalse(self.client.sent)

    async def test_effective_fee_and_preview_are_free(self):
        action, mid = await self.prepare()
        self.assertFalse(self.client.sent)
        text, kwargs = self.messages[-1]
        self.assertIn("5 ⭐", text)
        self.assertIn("19.25 ⭐", text)
        self.assertIn("14.25 ⭐", text)
        self.assertIn("-1000000000777", text)
        self.assertEqual(kwargs["buttons"][0][0].type.data, ("stars:" + action).encode())
        self.assertEqual(kwargs["reply_to"], mid - 1)

    async def test_double_tap_one_raw_message_and_real_cost(self):
        action, mid = await self.prepare()
        await asyncio.gather(self.tap(action, mid=mid), self.tap(action, mid=mid))
        await self.tap(action, mid=mid)
        self.assertEqual(len(self.client.sent), 1)
        request = self.client.sent[0]
        self.assertEqual(request.allow_paid_stars, 5)
        self.assertEqual(request.peer.channel_id, 777)
        self.assertEqual(request.message, self.messages[0][0])
        self.assertTrue(request.random_id)
        self.assertIsNone(request.schedule_date)
        self.assertIsNone(request.reply_markup)
        self.assertFalse(request.allow_paid_floodskip)
        self.assertIn("Actual cost • 5 ⭐", self.messages[-1][0])
        self.assertEqual(self.settings["last_posted"], {})

    async def test_cancel_replay_expiry_restart_and_wrong_chat(self):
        action, mid = await self.prepare()
        for wrong in ({"sender": 124}, {"chat": -100123}, {"mid": 99}):
            await self.tap(action, **wrong)
        await self.tap(action.replace("yes:", "no:"), mid=mid)
        await self.tap(action, mid=mid)
        action, mid = await self.prepare()
        self.panel.pending = replace(self.panel.pending, expires=0)
        await self.tap(action, mid=mid)
        action, mid = await self.prepare()
        self.panel.cancel()
        await self.tap(action, mid=mid)
        self.assertFalse(self.client.sent)

    async def test_changed_fee_balance_content_group_or_pause_needs_new_preview(self):
        for problem in ("higher", "lower", "unknown", "balance", "price", "group", "safety", "payer"):
            with self.subTest(problem=problem):
                self.setUp()
                action, mid = await self.prepare()
                if problem in ("higher", "lower", "unknown"):
                    self.client.price = {"higher": 6, "lower": 2, "unknown": None}[problem]
                elif problem == "balance":
                    self.client.balance = 2
                elif problem == "price":
                    self.items[0]["usd"] = 8
                elif problem == "group":
                    self.settings["emoji_slots"]["_stars_group"]["id"] = "12345"
                elif problem == "safety":
                    self.settings["safety"] = {"manual": True}
                else:
                    self.client.user_id = 555
                await self.tap(action, mid=mid)
                self.assertFalse(self.client.sent)
                self.assertIsNone(self.panel.pending)

    async def test_read_error_and_insufficient_balance_never_offer_confirm(self):
        self.client.price = None
        await self.tap("preview")
        self.assertIsNone(self.panel.pending)
        self.client.price = 25
        await self.tap("preview")
        self.assertIsNone(self.panel.pending)
        self.assertFalse(self.client.sent)

    async def test_message_rotation_never_spends_on_a_changed_preview(self):
        self.settings["emoji_slots"]["_wording"] = "rotate"
        self.settings["headlines_enabled"] = False
        action, mid = await self.prepare()
        self.settings["headline_index"] += 1
        await self.tap(action, mid=mid)
        self.assertFalse(self.client.sent)
        self.assertIn("Naya preview", self.messages[-1][0])

    async def test_formatting_only_change_invalidates_paid_approval(self):
        self.settings["emoji_slots"]["_layout"] = "stacked"
        action, mid = await self.prepare()
        draft = self.panel.pending
        self.settings["emoji_slots"]["_template"] = "cards"
        text, entities, products = await self.panel.plan(self.settings, True)
        self.assertEqual(products, draft.products)
        self.assertEqual(text, draft.text)
        self.assertNotEqual(entities, draft.entities)
        await self.tap(action, mid=mid)
        self.assertFalse(self.client.sent)
        self.assertIsNone(self.panel.pending)
        self.assertIn("Naya preview", self.messages[-1][0])

    async def test_hidden_price_or_stock_change_requires_fresh_approval(self):
        self.settings["emoji_slots"].update(_show_prices=False, _show_stock=False)
        for field in ("usd", "stock"):
            action, mid = await self.prepare()
            self.assertNotIn("USDT", self.panel.pending.text)
            self.items[0][field] += 1
            await self.tap(action, mid=mid)
            self.assertFalse(self.client.sent)
            self.assertIsNone(self.panel.pending)

    async def test_timeout_is_not_retried(self):
        self.client.fail_send = True
        action, mid = await self.prepare()
        await self.tap(action, mid=mid)
        await self.tap(action, mid=mid)
        self.assertEqual(len(self.client.sent), 1)
        self.assertIn("Stars history", self.messages[-1][0])

    async def test_missing_charge_is_checked_by_reading_only_that_message(self):
        self.client.get_messages = AsyncMock(return_value=types.Message(
            id=67, peer_id=types.PeerChannel(777), out=True, paid_message_stars=4))
        action, mid = await self.prepare()
        with patch("stars.receipt", return_value=(67, None)):
            await self.tap(action, mid=mid)
        self.assertEqual(len(self.client.sent), 1)
        self.client.get_messages.assert_awaited_once_with(self.client.sent[0].peer, ids=67)
        self.assertIn("Actual cost • 4 ⭐", self.messages[-1][0])

    async def test_panel_group_entry_and_cancel_invalidate_button(self):
        event = NS(sender_id=123, chat_id=123, message_id=1, answer=AsyncMock(),
                   data=b"stars:set", raw_text="@testgroup")
        with patch.multiple(bot, ADMIN_ID=123, panel_state=self.state,
                            stars_panel=self.panel, show_screen=AsyncMock()):
            await bot.on_panel_callback(event)
            self.assertEqual(self.state.prompt, "stars_group")
            await bot.on_panel_message(event)
            self.assertIn("1 post ki fee", self.messages[-1][0])
            event.data = b"stars:preview"
            await bot.on_panel_callback(event)
            event.data = self.messages[-1][1]["buttons"][0][0].type.data
            event.message_id = self.panel.pending.message_id
            event.raw_text = "/cancel"
            await bot.on_panel_message(event)
            await bot.on_panel_callback(event)
            self.assertIsNone(self.panel.pending)
            self.assertFalse(self.client.sent)

    async def test_exemption_never_allows_a_charge(self):
        self.client.price = 0
        action, mid = await self.prepare()
        self.assertFalse(self.client.sent)
        await self.tap(action, mid=mid)
        self.assertIsNone(self.client.sent[0].allow_paid_stars)

    async def test_normal_sender_cannot_use_stars_group(self):
        with patch.object(bot, "user_client", self.client, create=True):
            with self.assertRaises(StopPost):
                await bot.GroupSender(self.settings)._entity()
            self.client.chat.send_paid_messages_stars = None
            with self.assertRaises(StopPost):
                await bot.GroupSender(self.settings)._entity()
        self.assertFalse(self.client.sent)

    async def test_refuse_non_group_destinations(self):
        self.client.chat = types.User(id=777)
        with self.assertRaises(StopPost):
            await resolve_group(self.client, "@testuser")
        self.client.chat = group()
        self.client.chat.broadcast = True
        with self.assertRaises(StopPost):
            await quote(self.client, saved_group(self.settings))
        self.assertFalse(self.client.sent)
