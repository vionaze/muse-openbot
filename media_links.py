"""Private, short-lived media links, isolated from the Muse API and browser."""

import asyncio
import contextlib
import ipaddress
import json
import os
import re
import secrets
import socket
import time
from pathlib import Path

import uvicorn
from starlette.requests import Request
from starlette.responses import FileResponse, Response

from platform_tools import MEDIA, STATE

GRANTS = STATE / "media-links"
PORT = 20234
TTL = 24 * 3600
MIMES = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".avif": "image/avif",
}
FILENAME = re.compile(r"[A-Za-z0-9_-]{1,120}\.[a-z0-9]{2,5}")
LINK = re.compile(r"/m/([a-zA-Z0-9_-]{32})/([A-Za-z0-9_.-]+)")
PRIVATE = tuple(
    map(ipaddress.ip_network, ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12"))
)


def volume_ok():
    return MEDIA.is_dir() and not MEDIA.is_symlink() and not MEDIA.is_junction()


def interface(value=None):
    if not value:
        return ipaddress.ip_interface("127.0.0.1/32")
    if "/" not in value:
        raise ValueError("Specify the LAN subnet prefix")
    addr = ipaddress.ip_interface(value)
    if (
        not any(addr.ip in net for net in PRIVATE)
        or not 16 <= addr.network.prefixlen <= 30
        or addr.ip in (addr.network.network_address, addr.network.broadcast_address)
    ):
        raise ValueError("Use a private LAN address with a prefix between /16 and /30")
    return addr


def wifi():
    return interface(os.environ.get("MUSE_OPENBOT_LAN"))


def grant(path):
    path = Path(path)
    if (
        not volume_ok()
        or path.parent != MEDIA
        or not FILENAME.fullmatch(path.name)
        or path.suffix not in MIMES
        or path.is_symlink()
        or not path.is_file()
    ):
        raise ValueError("Invalid Muse output")
    GRANTS.mkdir(mode=0o700, exist_ok=True)
    ident = secrets.token_urlsafe(24)
    st = path.stat()
    item = {
        "file": path.name,
        "interface": str(wifi()),
        "size": st.st_size,
        "modified": st.st_mtime_ns,
        "expires": int(time.time()) + TTL,
    }
    fd = os.open(
        GRANTS / (ident + ".json"), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
    )
    with os.fdopen(fd, "w") as f:
        json.dump(item, f)
    return "/m/" + ident + "/" + path.name, item["expires"]


def load(ident):
    if not re.fullmatch(r"[A-Za-z0-9_-]{32}", ident):
        return None
    p = GRANTS / (ident + ".json")
    try:
        item = json.loads(p.read_text())
        if item["expires"] <= time.time():
            p.unlink(missing_ok=True)
            return None
        return item
    except (OSError, ValueError, KeyError, TypeError):
        return None


class Links:
    def __init__(self):
        self.server = self.task = self.address = self.timer = None
        self.until = 0

    async def handle(self, scope, receive, send):
        response = Response(status_code=404, headers={"cache-control": "no-store"})
        if scope["type"] != "http":
            return
        request = Request(scope)
        match = LINK.fullmatch(request.url.path)
        if (
            match
            and not request.headers.get("origin")
            and request.method in ("GET", "HEAD")
            and request.client
            and request.headers.get("host") == f"{self.address.ip}:{PORT}"
            and ipaddress.ip_address(request.client.host) in self.address.network
            and len(request.headers.get("range", "")) < 90
            and "," not in request.headers.get("range", "")
        ):
            ident, name = match.groups()
            row = load(ident)
            if (
                row
                and row.get("interface") == str(self.address)
                and name == row["file"]
                and FILENAME.fullmatch(name)
            ):
                path = MEDIA / name
                try:
                    st = path.stat()
                    if (
                        st.st_size == row["size"]
                        and st.st_mtime_ns == row["modified"]
                        and path.suffix in MIMES
                        and not path.is_symlink()
                        and path.is_file()
                        and volume_ok()
                        and st.st_dev == MEDIA.stat().st_dev
                    ):
                        response = FileResponse(
                            path,
                            media_type=MIMES[path.suffix],
                            filename=name,
                            content_disposition_type=(
                                "attachment"
                                if request.query_params.get("download") == "1"
                                else "inline"
                            ),
                            stat_result=st,
                            headers={
                                "Cache-Control": "private, no-store",
                                "X-Content-Type-Options": "nosniff",
                                "Referrer-Policy": "no-referrer",
                                "X-Robots-Tag": "noindex, nofollow",
                            },
                        )
                except OSError:
                    pass
        await response(scope, receive, send)

    async def start(self, expiry=None):
        if expiry is None:
            expiry = max(
                (
                    d["expires"]
                    for p in GRANTS.glob("*.json")
                    if (d := load(p.stem)) and d.get("interface") == str(wifi())
                ),
                default=0,
            )
        if expiry <= time.time():
            return False
        interface = await asyncio.to_thread(wifi)
        if not interface:
            return False
        if self.server and (
            self.address != interface or self.server.should_exit or self.task.done()
        ):
            await self.stop()
        if self.server is None:
            sock = socket.socket()
            try:
                if os.name != "nt":
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind((str(interface.ip), PORT))
                self.address = interface
                self.server = uvicorn.Server(
                    uvicorn.Config(
                        self.handle,
                        interface="asgi3",
                        lifespan="off",
                        proxy_headers=False,
                        access_log=False,
                        log_level="critical",
                        ws="none",
                        server_header=False,
                        limit_concurrency=16,
                        timeout_keep_alive=5,
                        timeout_graceful_shutdown=12,
                    )
                )
                self.task = asyncio.create_task(self.server.serve(sockets=[sock]))
                for _ in range(70):
                    if self.server.started:
                        break
                    if self.task.done():
                        break
                    await asyncio.sleep(0.02)
                if not self.server.started:
                    await self.stop()
                    sock.close()
                    return False
            except OSError:
                sock.close()
                return False
        self.until = max(self.until, expiry)
        if self.timer:
            self.timer.cancel()
        self.timer = asyncio.get_running_loop().call_later(
            max(0, self.until - time.time() + 1), self._expire
        )
        return True

    def _expire(self):
        if self.server and self.until <= time.time():
            self.server.should_exit = True
        for p in GRANTS.glob("*.json"):
            load(p.stem)

    async def stop(self):
        if self.timer:
            self.timer.cancel()
        if self.server:
            self.server.should_exit = True
            with contextlib.suppress(Exception):
                await self.task
        self.server = self.task = self.address = self.timer = None

    async def publish(self, path):
        route, expiry = await asyncio.to_thread(grant, path)
        if not await self.start(expiry):
            return None
        return f"http://{self.address.ip}:{PORT}" + route
