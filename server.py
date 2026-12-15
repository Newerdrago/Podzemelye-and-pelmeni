"""Веб-терминал игры с переподключением к временно отключённой партии."""
from __future__ import annotations

import asyncio
from collections import deque
import fcntl
import json
import os
import pty
import re
import signal
import struct
import termios
from aiohttp import web

ROOT = os.path.dirname(os.path.abspath(__file__))
INDEX = os.path.join(ROOT, "index.html")
PORT = int(os.getenv("PORT", "8000"))
# Отключённую партию можно восстановить в течение 10 минут.
SESSION_GRACE = 600
MAX_HISTORY = 1024 * 1024
SAVE_ID = re.compile(r"^[a-f0-9]{48}$")
SESSION_ID = re.compile(r"^[a-zA-Z0-9_-]{16,128}$")
_sessions: dict[str, "GameSession"] = {}


class GameSession:
    def __init__(self, session_id: str, rows: int = 40, cols: int = 100, save_id: str | None = None) -> None:
        self.session_id = session_id
        self.save_id = save_id
        self.proc = None
        self.ws: web.WebSocketResponse | None = None
        self.reader_task: asyncio.Task | None = None
        self.expiry_task: asyncio.Task | None = None
        self.rows = max(10, min(rows, 200))
        self.cols = max(24, min(cols, 400))
        self.history: deque[bytes] = deque()
        self.history_size = 0
        self.lock = asyncio.Lock()
        self.stopped = False

    async def start(self) -> None:
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", self.rows, self.cols, 0, 0))
        env = dict(os.environ, TERM="xterm-256color", PYTHONUNBUFFERED="1")
        env.setdefault("DND_THEME", "dark")
        env["DND_WEB"] = "1"
        if self.save_id:
            env["DND_SAVE_PATH"] = os.path.join(ROOT, "saves", self.save_id + ".json")
        else:
            env.pop("DND_SAVE_PATH", None)
        env.pop("DND_AUTOSTART", None)
        env.pop("COLUMNS", None)
        env.pop("LINES", None)
        try:
            self.proc = await asyncio.create_subprocess_exec(
                "python3", "main.py", cwd=ROOT, stdin=slave,
                stdout=slave, stderr=slave, env=env, start_new_session=True,
            )
        finally:
            os.close(slave)
        self.master_fd = master
        os.set_blocking(master, False)
        self.reader_task = asyncio.create_task(self._pump())

    async def _pump(self) -> None:
        loop = asyncio.get_running_loop()
        while not self.stopped:
            try:
                data = await loop.run_in_executor(None, self._read_chunk)
            except (OSError, asyncio.CancelledError):
                break
            if data is None:
                break
            if data:
                async with self.lock:
                    self.history.append(data)
                    self.history_size += len(data)
                    while self.history_size > MAX_HISTORY and len(self.history) > 1:
                        self.history_size -= len(self.history.popleft())
                    if self.ws is not None and not self.ws.closed:
                        try:
                            await self.ws.send_bytes(data)
                        except (ConnectionError, RuntimeError):
                            pass
            await asyncio.sleep(0.01)

    def _read_chunk(self, size: int = 8192) -> bytes | None:
        try:
            return os.read(self.master_fd, size)
        except BlockingIOError:
            return b""
        except OSError:
            return None

    async def attach(self, ws: web.WebSocketResponse, resumed: bool) -> None:
        if self.expiry_task:
            self.expiry_task.cancel()
            self.expiry_task = None
        # Связь с вкладкой могла оборваться, пока старый сокет ещё не закрылся.
        previous = self.ws
        if previous is not None and previous is not ws and not previous.closed:
            await previous.close(code=1000, message=b"reconnected")
        async with self.lock:
            self.ws = ws
            await ws.send_str(json.dumps({"type": "ready", "resumed": resumed}))
            for chunk in self.history:
                await ws.send_bytes(chunk)

    def detach(self, ws: web.WebSocketResponse) -> None:
        if self.ws is not ws or self.stopped:
            return
        self.ws = None
        self.expiry_task = asyncio.create_task(self._expire())

    async def _expire(self) -> None:
        try:
            await asyncio.sleep(SESSION_GRACE)
            if self.ws is None and _sessions.get(self.session_id) is self:
                _sessions.pop(self.session_id, None)
                self.stop()
        except asyncio.CancelledError:
            pass

    def write(self, data: bytes) -> None:
        if self.stopped:
            return
        try:
            os.write(self.master_fd, data)
        except OSError:
            pass

    def resize(self, rows: int, cols: int) -> None:
        self.rows, self.cols = max(10, min(rows, 200)), max(24, min(cols, 400))
        try:
            fcntl.ioctl(self.master_fd, termios.TIOCSWINSZ,
                        struct.pack("HHHH", self.rows, self.cols, 0, 0))
            if self.proc and self.proc.returncode is None:
                os.kill(self.proc.pid, signal.SIGWINCH)
        except OSError:
            pass

    def stop(self) -> None:
        if self.stopped:
            return
        self.stopped = True
        if self.expiry_task and self.expiry_task is not asyncio.current_task():
            self.expiry_task.cancel()
        if self.proc and self.proc.returncode is None:
            try:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
            except OSError:
                pass
        if self.reader_task:
            self.reader_task.cancel()
        if hasattr(self, "master_fd"):
            try:
                os.close(self.master_fd)
            except OSError:
                pass


async def index(request: web.Request) -> web.StreamResponse:
    return web.FileResponse(INDEX)


async def ws_handler(request: web.Request) -> web.WebSocketResponse:
    ws = web.WebSocketResponse(max_msg_size=4 * 1024 * 1024, heartbeat=40)
    await ws.prepare(request)
    try:
        first = await asyncio.wait_for(ws.receive(), timeout=8)
        if first.type != web.WSMsgType.TEXT:
            await ws.close(code=1008, message=b"missing session")
            return ws
        hello = json.loads(first.data)
        session_id = hello.get("session", "")
        if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
            await ws.close(code=1008, message=b"invalid session")
            return ws
        save_id = hello.get("save_id")
        if save_id is not None and (not isinstance(save_id, str) or not SAVE_ID.fullmatch(save_id)):
            await ws.close(code=1008, message=b"invalid save id")
            return ws
        rows, cols = int(hello.get("rows", 40)), int(hello.get("cols", 100))
    except (asyncio.TimeoutError, ValueError, TypeError, json.JSONDecodeError):
        await ws.close(code=1008, message=b"invalid request")
        return ws

    session = _sessions.get(session_id)
    resumed = bool(session and not session.stopped and session.proc and session.proc.returncode is None)
    if not resumed:
        if session:
            session.stop()
        session = GameSession(session_id, rows, cols, save_id)
        _sessions[session_id] = session
        try:
            await session.start()
        except Exception:
            _sessions.pop(session_id, None)
            session.stop()
            raise
    assert session is not None
    try:
        session.resize(rows, cols)
        await session.attach(ws, resumed)
        async for msg in ws:
            if msg.type == web.WSMsgType.TEXT:
                try:
                    payload = json.loads(msg.data)
                    kind = payload.get("type")
                    if kind == "input":
                        session.write(str(payload.get("data", "")).encode("utf-8"))
                    elif kind == "resize":
                        session.resize(int(payload["rows"]), int(payload["cols"]))
                    elif kind == "ping":
                        await ws.send_str(json.dumps({"type": "pong"}))
                except (ValueError, TypeError, KeyError):
                    continue
            elif msg.type == web.WSMsgType.ERROR:
                break
    finally:
        session.detach(ws)
    return ws


async def restart(request: web.Request) -> web.Response:
    """Перезапустить только партию, принадлежащую запрашивающей вкладке."""
    try:
        payload = await request.json()
        session_id = payload.get("session", "")
    except (ValueError, TypeError):
        return web.json_response({"ok": False}, status=400)
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
        return web.json_response({"ok": False}, status=400)
    session = _sessions.pop(session_id, None)
    if session:
        session.stop()
        if session.ws and not session.ws.closed:
            await session.ws.close(code=1000, message=b"restart")
    return web.json_response({"ok": True})


async def on_shutdown(app: web.Application) -> None:
    for session in list(_sessions.values()):
        session.stop()
    _sessions.clear()


@web.middleware
async def file_client_cors(request: web.Request, handler):
    """Локальный HTML-файл (origin null) может перезапустить свою сессию."""
    if request.path == "/restart" and request.method == "OPTIONS":
        response = web.Response(status=204)
    else:
        response = await handler(request)
    if request.path == "/restart":
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return response


def create_app() -> web.Application:
    app = web.Application(middlewares=[file_client_cors])
    app.router.add_get("/", index)
    app.router.add_get("/ws", ws_handler)
    app.router.add_post("/restart", restart)
    app.router.add_options("/restart", restart)
    app.router.add_static("/static", os.path.join(ROOT, "static"))
    app.on_shutdown.append(on_shutdown)
    return app


if __name__ == "__main__":
    web.run_app(create_app(), host="0.0.0.0", port=PORT, print=None)
