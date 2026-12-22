"""Apne PC par chalao, SESSION_STRING banega. Kisi ko mat bhejo.

    pip install telethon
    API_ID=... API_HASH=... python generate_session.py
"""
import os

from telethon.sessions import StringSession
from telethon.sync import TelegramClient

with TelegramClient(StringSession(), int(os.environ["API_ID"]),
                    os.environ["API_HASH"]) as client:
    print(client.session.save())
