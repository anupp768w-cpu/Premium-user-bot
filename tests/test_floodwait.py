"""Offline regressions for group lookups, RPC waits and panel controls."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from telethon.errors import FloodWaitError
from telethon.tl.functions.contacts import ResolveUsernameRequest
from telethon.tl.functions.messages import SendMessageRequest

import core
import panel
from stars import StopPost

with patch.dict(os.environ, {
    "API_ID": "1", "API_HASH": "test", "SESSION_STRING": "test",
    "SUPABASE_URL": "https://db.invalid", "SUPABASE_KEY": "test",
    "CONTROL_BOT_TOKEN": "test", "ADMIN_ID": "123",
}):
    import bot


class FloodTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = core.merge_settings({"group_target": "@example", "enabled": True})
        self.client = SimpleNamespace(get_entity=AsyncMock(return_value=SimpleNamespace()))
        for ctx in (patch.object(bot, "user_client", self.client, create=True),
                    patch.object(bot, "_group_cache", None)):
            ctx.start()
            self.addCleanup(ctx.stop)

    async def test_lookup_reused_only_for_same_group_within_ttl(self):
        with patch.object(bot, 'time', monotonic=lambda: 1):
            for _ in range(3):
                await bot.GroupSender(self.settings)._entity()
            self.client.get_entity.assert_awaited_once_with("@example")
            self.settings["group_target"] = "-1001234567890"
            await bot.GroupSender(self.settings)._entity()
            self.client.get_entity.assert_awaited_with(-1001234567890)
        with patch.object(bot, 'time', monotonic=lambda: 601):
            await bot.GroupSender(self.settings)._entity()
        self.assertEqual(self.client.get_entity.await_count, 3)

    async def test_paid_group_check_also_runs_on_cached_target(self):
        entity = await bot.GroupSender(self.settings)._entity()
        entity.send_paid_messages_stars = 1
        with self.assertRaises(StopPost):
            await bot.GroupSender(self.settings)._entity()

    async def test_lookup_wait_blocks_force_until_expiry_then_resumes(self):
        error = FloodWaitError(ResolveUsernameRequest("example"), capture=19685)
        self.client.get_entity.side_effect = [error, SimpleNamespace()]
        plan = SimpleNamespace(items=[], headline="")
        alert, save, persist = AsyncMock(), AsyncMock(), AsyncMock()

        async def cycle(now, force=False):
            return await core.run_cycle(self.settings, AsyncMock(return_value=[]),
                                        bot.GroupSender(self.settings), alert, save,
                                        now=now, force=force, save_patch=persist)

        with patch.object(core, "build_plan", return_value=plan), \
                patch.object(bot, "send_plan", AsyncMock(return_value=SimpleNamespace(id=7))) as send:
            self.assertIsNone(await cycle(100))
            self.assertIn("ResolveUsernameRequest", alert.await_args.args[0])
            self.assertEqual(persist.await_args.args[0]["safety"]["paused_until"], 19785)
            self.assertIn("05:28:05", panel.safety_line(self.settings, now=100))
            self.assertIsNone(await cycle(19784, force=True))
            send.assert_not_awaited()
            self.assertEqual(self.client.get_entity.await_count, 1)
            self.assertEqual(await cycle(19785), 7)
            send.assert_awaited_once()
            self.assertFalse(core.safety_status(self.settings, now=19785)[0])

    async def test_old_resume_button_and_command_preserve_legacy_wait(self):
        self.settings["safety"] = {"paused_until": 200, "reason": "FloodWait 100s"}
        for screen in (panel.home_screen(self.settings, now=100),
                       panel.status_screen(self.settings, {}, now=100)):
            self.assertNotIn("resume_safety", str(screen.buttons))
        event = SimpleNamespace(raw_text="/resume", reply=AsyncMock())
        with patch("time.time", return_value=100), \
                patch.object(bot, "load_settings", AsyncMock(return_value=self.settings)), \
                patch.object(bot, "save_settings", AsyncMock()) as save:
            await bot.on_saved_command(event)
            save.assert_not_awaited()
            self.assertIn("00:01:40", event.reply.await_args.args[0])

    def test_manual_pause_can_still_be_cleared(self):
        self.settings["safety"] = {"manual": True, "reason": "mute"}
        result = panel.apply_callback("resume_safety", self.settings, panel.PanelState())
        self.assertEqual(result.patch["safety"], core.cleared_safety())

    def test_send_wait_identifies_request_without_message_text(self):
        error = FloodWaitError(SendMessageRequest(None, "private message"), capture=99)
        state, notice = core.apply_send_error({}, error, now=100)
        self.assertIn("SendMessageRequest", notice)
        self.assertNotIn("private message", notice)
        self.assertEqual(state["paused_until"], 199)
