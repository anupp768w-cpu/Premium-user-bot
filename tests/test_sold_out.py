"""Selected variants remain listed at zero stock, with no invented API items."""
import asyncio
import os
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from catalog import parse_catalog
from core import build_plan, merge_settings, run_cycle
from panel import PanelState, apply_callback, selected_screen

with patch.dict(os.environ, {
    "API_ID": "1", "API_HASH": "test", "SESSION_STRING": "test",
    "SUPABASE_URL": "https://db.invalid", "SUPABASE_KEY": "test",
    "CONTROL_BOT_TOKEN": "test", "ADMIN_ID": "123",
}):
    import bot


class SoldOutTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.keys = ["chatgpt_3m", "chatgpt_1m", "chatgpt_6m"]
        self.settings = merge_settings({
            "group_target": "@example", "enabled": True,
            "selected": [{"key": key, "always": False} for key in self.keys],
            "emoji_slots": {"_show_stock": False, "_template": "cards"},
        })
        self.raw = {"ok": True, "products": [
            {"key": "chatgpt_" + term, "name": "ChatGPT " + term,
             "stock": 0, "usd": "8.00", "price_usd": "6.72"}
            for term in ("1m", "3m", "6m")
        ]}

    def test_hidden_stock_cards_look_identical_at_zero_stock(self):
        for reseller in (False, True):
            for prices in (False, True):
                with self.subTest(reseller=reseller, prices=prices):
                    self.settings["emoji_slots"].update(
                        _reseller=reseller, _show_prices=prices,
                        sold_out={"id": "12345", "fallback": "❌"})
                    products = parse_catalog(self.raw, reseller=reseller)
                    empty = build_plan(self.settings, products)
                    full = build_plan(self.settings, [dict(p, stock=8) for p in products])
                    self.assertEqual([p["key"] for p in empty.items], self.keys)
                    self.assertEqual([p["stock"] for p in empty.items], [0, 0, 0])
                    self.assertEqual(empty.text.count("ChatGPT"), 3)
                    self.assertNotIn("sold out", empty.text.lower())
                    self.assertNotIn("❌", empty.text)
                    self.assertEqual(empty.text, full.text)
                    self.assertEqual(empty.entities, full.entities)

    async def test_automatic_post_with_every_selected_item_sold_out(self):
        self.settings["emoji_slots"]["_show_stock"] = True
        for reseller in (False, True):
            self.settings["emoji_slots"]["_reseller"] = reseller
            products = parse_catalog(self.raw, reseller=reseller)
            sender = AsyncMock()
            sender.send.return_value = 7
            await run_cycle(self.settings, AsyncMock(return_value=products), sender,
                            AsyncMock(), AsyncMock(), save_patch=AsyncMock())
            sender.send.assert_awaited_once()
            plan = sender.send.await_args.args[0]
            self.assertEqual([item["key"] for item in plan.items], self.keys)
            self.assertEqual(plan.text.count("Sold out"), 3)
            self.assertEqual(plan.text.count("6.72 USDT" if reseller else "8.00 USDT"), 3)
            self.assertEqual(sum(e["type"] == "strike" for e in plan.entities), 3)
            self.assertEqual(plan.hidden, [])
            products[0]["stock"] = 7
            self.assertEqual(build_plan(self.settings, products).text.count("Sold out"), 2)

    def test_per_item_mode_keeps_individual_preferences(self):
        products = parse_catalog(self.raw)
        state = PanelState()
        self.settings["emoji_slots"]["_show_prices"] = False
        def tap(data):
            self.settings.update(apply_callback(data, self.settings, state).patch)
        tap("soldout:item:0")
        tap("always:" + state.key_token(self.keys[0]) + ":0")
        self.assertEqual(build_plan(self.settings, products).hidden, self.keys[1:])
        tap("soldout:all:0")
        plan = build_plan(self.settings, products)
        self.assertEqual(plan.text.count("ChatGPT"), 3)
        self.assertNotIn("Sold out", plan.text)
        self.assertNotIn("USDT", plan.text)
        tap("soldout:item:0")
        self.assertEqual(build_plan(self.settings, products).hidden, self.keys[1:])

    async def test_preview_distinguishes_sold_out_and_absent_products(self):
        self.settings["emoji_slots"]["_reseller"] = True
        products = parse_catalog(self.raw, reseller=True)[:2]
        control = AsyncMock()
        with patch.multiple(bot, load_settings=AsyncMock(return_value=self.settings),
                            fetch_products=AsyncMock(return_value=products),
                            fetch_auto_emoji_slots=AsyncMock(), info={},
                            send_plan=AsyncMock(), control_bot=control):
            await bot.send_preview(123)
            summary = control.send_message.await_args.args[1]
            self.assertIn("Showing 2/3 selected", summary)
            self.assertNotIn("sold out", summary.lower())
            self.assertIn("Missing from reseller API: 1", summary)
            self.settings["emoji_slots"]["_show_stock"] = True
            await bot.send_preview(123)
        summary = control.send_message.await_args.args[1]
        self.assertIn("Showing 2/3 selected · 2 sold out", summary)
        self.assertIn("Missing from reseller API: 1", summary)
        screen = selected_screen(self.settings, PanelState(), 0, {p["key"]: p for p in products})
        self.assertIn("Missing from feed", str(screen.buttons))
        self.assertIn("✅ Show all", str(screen.buttons))

    async def test_quick_selection_taps_do_not_overwrite_other_variants(self):
        state = PanelState()
        self.settings["selected"] = []
        async def load():
            snapshot = deepcopy(self.settings)
            await asyncio.sleep(0)
            return snapshot
        events = [SimpleNamespace(sender_id=123, chat_id=123, message_id=5,
                                  data=f"toggle:{state.key_token(key)}:0".encode(),
                                  answer=AsyncMock()) for key in self.keys]
        with patch.multiple(bot, ADMIN_ID=123, stars_panel=None, panel_state=state,
                            _panel_settings_lock=asyncio.Lock(), load_settings=load,
                            save_settings=AsyncMock(side_effect=self.settings.update),
                            show_screen=AsyncMock()):
            await asyncio.gather(*(bot.on_panel_callback(event) for event in events))
        self.assertEqual([row["key"] for row in self.settings["selected"]], self.keys)
