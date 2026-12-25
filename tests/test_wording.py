"""Message selection and rotation without connecting to Telegram."""
import unittest
from dataclasses import replace
from unittest.mock import AsyncMock

from catalog import parse_catalog
from core import build_plan, merge_settings, run_cycle
from design import Design, TEMPLATES, WORDING
from panel import design_buttons
from wording import MESSAGES


class WordingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.items = parse_catalog({"ok": True, "products": [
            {"key": "expired", "name": "Old plan", "usd": "0.01", "stock": 0},
            {"key": "c", "name": "CapCut Pro", "usd": "2.85", "stock": 1},
            {"key": "h", "name": "HMA VPN", "usd": "1.045", "stock": 5},
        ]})
        self.settings = merge_settings({
            "group_target": "@example", "enabled": True,
            "selected": [{"key": "expired", "always": True}, "c", "h"],
            "emoji_slots": {"_names": {"h": "HMA 30D"}, "_show_stock": False},
        })
        self.draft = Design("ledger", "clean", "compact", "rotate")

    def use(self, mode):
        self.settings.update(replace(self.draft, wording=mode).patch(self.settings))

    def test_same_layout_nine_different_messages(self):
        self.assertEqual(set(MESSAGES), set(TEMPLATES))
        intros, lists = set(), set()
        for key, message in MESSAGES.items():
            self.use(key)
            text = build_plan(self.settings, self.items).text
            head, intro, products, footer = text.split("\n\n")
            self.assertIn(message.title, head)
            self.assertIn(message.action + " @TheCupponsStoreBot", footer)
            self.assertNotIn("Old plan", intro)
            self.assertNotIn("0.01", intro)
            if key == "spotlight":
                self.assertIn("CapCut Pro for 2.85 USDT", intro)
            if key == "price":
                self.assertIn("HMA 30D", intro)
                self.assertIn("1.045 USDT", intro)
            intros.add(intro)
            lists.add(products)
        self.assertEqual(len(intros), 9)
        self.assertEqual(len(lists), 1)

    def test_keyboard_preserves_layout_and_list_only_restores_original(self):
        original = build_plan(self.settings, self.items)
        active = Design.current(self.settings)
        self.assertEqual(active.wording, "plain")
        for key in WORDING:
            draft = replace(self.draft, wording=key)
            buttons = design_buttons(draft, active, words=True)
            targets = [data for row in buttons for _, data in row]
            for mode in WORDING:
                self.assertIn("words:" + replace(draft, wording=mode).code, targets)
            for data in targets:
                self.assertLessEqual(len(data.encode()), 64)
            self.assertEqual(Design.parse(draft.code), draft)
        self.assertEqual(Design.parse("ledger:clean:compact").wording, "plain")
        self.assertIsNone(Design.parse("ledger:clean:compact:unknown"))
        self.use("spotlight")
        self.settings.update(active.patch(self.settings))
        self.assertEqual(build_plan(self.settings, self.items), original)

    def test_sold_out_custom_headline_and_footer(self):
        self.use("price")
        self.settings.update(headlines=["My own title"], footer_mode="custom", footer_text="Custom footer")
        for item in self.items:
            item["stock"] = 0
        plan = build_plan(self.settings, self.items)
        self.assertEqual(plan.headline, "My own title")
        self.assertNotIn("sold out", plan.text.lower())
        self.assertIn("Old plan", plan.text)
        self.settings["emoji_slots"]["_show_stock"] = True
        self.assertIn("currently sold out", build_plan(self.settings, self.items).text)
        self.assertNotIn("most affordable", plan.text)
        self.assertTrue(plan.text.endswith("Custom footer"))
        self.settings.update(footer_mode="none")
        self.assertNotIn("@", build_plan(self.settings, self.items).text)

    async def test_rotate_only_after_success_even_without_headlines(self):
        self.use("rotate")
        self.settings["headlines_enabled"] = False
        sender, save_patch = AsyncMock(), AsyncMock()
        sender.send.return_value = 11
        bodies = []
        for i in range(9):
            before = build_plan(self.settings, self.items).text
            self.assertEqual(before, build_plan(self.settings, self.items).text)
            bodies.append(before.split("\n\n")[1])
            await run_cycle(self.settings, AsyncMock(return_value=self.items), sender,
                            AsyncMock(), AsyncMock(), save_patch=save_patch)
            self.assertEqual(sender.send.await_args.args[0].text, before)
            self.assertEqual(save_patch.await_args.args[0]["headline_index"], i + 1)
        self.assertEqual(len(set(bodies)), 9)
        sender.send.side_effect = RuntimeError("offline")
        await run_cycle(self.settings, AsyncMock(return_value=self.items), sender,
                        AsyncMock(), AsyncMock(), save_patch=save_patch)
        self.assertEqual(self.settings["headline_index"], 9)
        self.assertEqual(build_plan(self.settings, self.items).text.split("\n\n")[1], bodies[0])
