"""
socketio_manager.py
───────────────────
Central Socket.IO server instance shared across the app.

Install:
    pip install python-socketio[asyncio] python-socketio[aiohttp]
    # or if using uvicorn/starlette:
    pip install python-socketio[asyncio]
"""

import socketio

# async-mode server; cors_allowed_origins should be tightened in production
sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins="*",        # tighten in production
    logger=False,
    engineio_logger=False,
)

