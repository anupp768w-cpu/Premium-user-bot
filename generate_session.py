"""Run python generate_session.py in Termux or on a trusted computer.
Keep the printed session private. API_ID and API_HASH can also be set via environment variables.
"""
import asyncio
import os
from getpass import getpass

from telethon import TelegramClient
from telethon.sessions import StringSession


async def main():
    api_id = int(os.getenv("API_ID") or input("API ID: ").strip())
    api_hash = os.getenv("API_HASH") or getpass("API Hash: ").strip()
    async with TelegramClient(
        StringSession(), api_id, api_hash, device_model="Premium Userbot"
    ) as client:
        print(client.session.save())


if __name__ == "__main__":
    asyncio.run(main())
