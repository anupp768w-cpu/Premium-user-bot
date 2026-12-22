"""Exercise the Render startup sequence without network calls or real credentials."""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

with patch.dict(os.environ, {
    "API_ID": "1", "API_HASH": "test", "SESSION_STRING": "test",
    "SUPABASE_URL": "https://db.invalid", "SUPABASE_KEY": "test",
    "CONTROL_BOT_TOKEN": "test", "ADMIN_ID": "123",
}):
    import bot


class StartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_early_request_does_not_reopen_client(self):
        client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=[{"enabled": False}])
        ))
        user = MagicMock(connect=AsyncMock(), is_user_authorized=AsyncMock(return_value=True),
                         get_me=AsyncMock(), run_until_disconnected=AsyncMock())
        panel = MagicMock(start=AsyncMock(), run_until_disconnected=AsyncMock(),
                          send_message=AsyncMock())
        server = MagicMock()
        # The real event loop may run background tasks before start_server returns.
        async def start_server(*args):
            await bot.load_settings()
            return server

        async def poster():
            await bot.load_settings()

        with (
            patch.object(bot, "TelegramClient", side_effect=[user, panel]),
            patch.object(bot, "StringSession"),
            patch.object(bot.httpx, "AsyncClient", return_value=client),
            patch.object(bot, "poster_loop", poster),
            patch.object(bot, "fetch_auto_emoji_slots", AsyncMock()),
            patch.object(bot.asyncio, "start_server", start_server),
            patch.object(bot, "_last_alert", {}),
            patch.object(bot, "control_bot", None),
        ):
            await bot.main()
        server.__aexit__.assert_awaited_once()
        self.assertTrue(client.is_closed)
        user.run_until_disconnected.assert_awaited_once()
        panel.run_until_disconnected.assert_awaited_once()
