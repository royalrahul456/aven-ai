"""Start a private browser session without Telegram polling."""
import asyncio
import secrets
import webbrowser
from pathlib import Path
from aiohttp import web
from bot.webchat import install_chat
from database.db import db_manager


async def serve():
    db_manager.is_postgres = False
    db_manager.db_path = str(Path(__file__).parent / "data" / "desktop.db")
    await db_manager.initialize()
    token = secrets.token_urlsafe(32)
    app = web.Application()
    install_chat(app, desktop_token=token)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    url = f"http://127.0.0.1:{runner.addresses[0][1]}/app#session={token}"
    print("Aven is running locally. Press Ctrl+C to close the session.")
    if not webbrowser.open(url):
        print("Open this private link on this computer:", url)
    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()
        await db_manager.close()


if __name__ == "__main__":
    try:
        asyncio.run(serve())
    except KeyboardInterrupt:
        pass
