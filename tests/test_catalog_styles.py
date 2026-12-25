"""English post styles, visibility and rotation, entirely offline."""
import itertools
import json
import unicodedata
import unittest
from unittest.mock import AsyncMock

from catalog import parse_catalog, price_label
from core import build_plan, merge_settings, run_cycle
from design import Design, STYLES, TEMPLATES, WORDING
from logos import LAYOUTS, show_payments, show_prices, show_stock
from panel import (PanelState, apply_callback, home_screen, products_screen,
                   selected_screen, status_screen)
from render import utf16_len, utf16_slice
from wording import EXTRA_MESSAGES


class CatalogStyles(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.items = parse_catalog({"ok": True, "products": [
            {"key": "a", "name": "Music 30 days", "stock": 8, "usd": "10.99"},
            {"key": "b", "name": "Video", "stock": 0, "usd": "5.05"},
        ]})
        self.settings = merge_settings({
            "selected": ["a", {"key": "b", "always": True}],
            "enabled": True, "group_target": "@example",
            "emoji_slots": {"_brand_pack": {}, "upi": {"id": "123", "fallback": "📲"}},
            "brand_emojis": {"a": {"id": "456", "fallback": "🎧"}},
        })

    def toggle(self, key):
        result = apply_callback("toggle_" + key, self.settings, PanelState())
        self.settings.update(result.patch)
        self.settings = merge_settings(json.loads(json.dumps(self.settings)))

    def check_hidden(self, plan):
        text = unicodedata.normalize("NFKC", plan.text)
        self.assertNotRegex(text.lower(), r"10\.99|5\.05|usdt|price")
        self.assertIn("Music 30 days", text)
        self.assertIn("Video", text)
        self.assertEqual("Sold out" in text, show_stock(self.settings))
        if self.settings["footer_mode"] == "bot":
            self.assertIn("@TheCupponsStoreBot", text)
        for entity in plan.entities:
            content = utf16_slice(plan.text, entity["offset"], entity["length"])
            self.assertEqual(utf16_len(content), entity["length"])
            if entity.get("document_id") == 456:
                self.assertEqual(content, "🎧")

    def test_usdt_toggle_persists_independently_of_price_visibility(self):
        original = build_plan(self.settings, self.items)
        self.assertIn(("💵 USDT: ON · 1.90 USDT", "toggle_usdt"),
                      sum(home_screen(self.settings).buttons, []))
        self.toggle("prices")
        self.toggle("usdt")
        hidden = build_plan(self.settings, self.items)
        self.check_hidden(hidden)
        self.assertNotIn("$", hidden.text)
        self.toggle("prices")
        self.assertIn(("💵 USDT: OFF · $1.90", "toggle_usdt"),
                      sum(home_screen(self.settings).buttons, []))
        self.assertIn("Price format: $1.90", status_screen(self.settings, {}).text)
        state = PanelState()
        for screen in (products_screen(self.items, self.settings, state),
                       selected_screen(self.settings, state, 0, {p["key"]: p for p in self.items})):
            self.assertIn("$10.99", str(screen.buttons))
            self.assertNotIn("USDT", str(screen.buttons))
        self.toggle("usdt")
        self.assertEqual(build_plan(self.settings, self.items), original)

    def test_dollar_setting_does_not_change_fresh_defaults(self):
        settings = merge_settings({})
        settings["emoji_slots"]["_show_usdt"] = False
        self.assertIn("USDT: ON", str(home_screen(merge_settings({})).buttons))

    def test_prices_have_two_decimal_places_and_round_half_up(self):
        for value, expected in [("0", "0.00"), ("10", "10.00"), ("1.2", "1.20"),
                                ("2.6628", "2.66"), ("0.7056", "0.71"), ("0.01764", "0.02"),
                                ("1.045", "1.05"), ("9.995", "10.00"), ("1E-6", "0.00")]:
            with self.subTest(value=value):
                self.assertEqual(price_label(value, usdt=False), "$" + expected)
                self.assertEqual(price_label(value), expected + " USDT")

    def test_dollar_templates_intros_and_ledger_entities(self):
        self.toggle("usdt")
        for template, layout in itertools.product(TEMPLATES, LAYOUTS):
            with self.subTest(template=template, layout=layout):
                self.settings.update(Design(template, "press", layout).patch(self.settings))
                plan = build_plan(self.settings, self.items)
                self.assertNotIn("USDT", plan.text)
                self.assertIn("$5.05", plan.text)
                self.assertEqual(plan.text.count("$10.99"), 2 if template in ("price", "spotlight") else 1)
                if template == "ledger":
                    amounts = [utf16_slice(plan.text, e["offset"], e["length"])
                               for e in plan.entities if e["type"] == "code"]
                    self.assertEqual(amounts, ["10.99", "5.05"])

    def test_all_designs_without_prices(self):
        self.toggle("prices")
        for template, style, layout in itertools.product(TEMPLATES, STYLES, LAYOUTS):
            with self.subTest(template=template, style=style, layout=layout):
                self.settings.update(Design(template, style, layout).patch(self.settings))
                self.check_hidden(build_plan(self.settings, self.items))
        for mode in WORDING:
            for i in range(10):
                self.settings.update(Design("price", "edition", wording=mode).patch(self.settings))
                self.settings.update(headline_index=i, headlines_enabled=bool(i % 2))
                self.check_hidden(build_plan(self.settings, self.items))

    def test_independent_toggles_restore_original_and_keep_storage(self):
        original = build_plan(self.settings, self.items)
        self.assertTrue(show_prices(self.settings) and show_payments(self.settings))
        self.toggle("payments")
        plan = build_plan(self.settings, self.items)
        self.assertIn("10.99 USDT", plan.text)
        self.assertNotIn("Binance Pay", plan.text)
        self.assertNotIn("UPI", plan.text)
        self.assertFalse(any(e.get("document_id") == 123 for e in plan.entities))
        self.toggle("prices")
        self.toggle("stock")
        plan = build_plan(self.settings, self.items)
        self.check_hidden(plan)
        self.assertNotIn("in stock", plan.text)
        self.assertNotIn(" — ", plan.text)
        self.assertIn("Prices: OFF", status_screen(self.settings, {}).text)
        buttons = sum(home_screen(self.settings).buttons, [])
        self.assertIn(("💳 Payments: OFF", "toggle_payments"), buttons)
        self.assertIn(("💰 Prices: OFF", "toggle_prices"), buttons)
        for key in ("stock", "payments", "prices"):
            self.toggle(key)
        self.assertEqual(original, build_plan(self.settings, self.items))

    def test_named_amounts_are_removed_before_generating_intro_and_entities(self):
        self.toggle("prices")
        self.settings.update(footer_mode="custom", footer_text="Orders from ₹799",
                             headlines=["Just $10.99", "Weekly picks"])
        self.settings["emoji_slots"].update(_wording="pick", _names={"a": "Music 30 days — 10.99 USDT"})
        plan = build_plan(self.settings, self.items)
        self.check_hidden(plan)
        self.assertEqual(plan.headline, "Weekly picks")
        self.assertNotIn("799", plan.text)
        self.assertNotIn("Orders from", plan.text)
        self.assertEqual(plan.text.count("Music 30 days"), 2)
        self.toggle("prices")
        self.assertIn("₹799", build_plan(self.settings, self.items).text)

    async def test_new_six_rotate_with_headlines_off(self):
        self.toggle("prices")
        self.settings.update(Design("classic", "bloom", "compact", "mix").patch(self.settings))
        self.settings["headlines_enabled"] = False
        sender = AsyncMock()
        sender.send.return_value = 42
        first = build_plan(self.settings, self.items)
        bodies = []
        for _ in EXTRA_MESSAGES:
            await run_cycle(self.settings, AsyncMock(return_value=self.items), sender,
                            AsyncMock(), AsyncMock(), save_patch=AsyncMock())
            bodies.append(sender.send.await_args.args[0].text)
        self.assertEqual(len(set(bodies)), 6)
        self.assertEqual(bodies[0], first.text)
        self.assertEqual(build_plan(self.settings, self.items).text, first.text)
