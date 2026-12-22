"""Desktop entry point for the pinned Nbill27/muse-opencode checkout.
A dedicated Chrome profile owns the login. Never read or export browser credentials.
"""

import asyncio
import contextlib
import hmac
import json
import logging
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from media_links import interface
from platform_tools import (
    MEDIA,
    PROFILE,
    STATE,
    VERIFIED,
    WINDOWS,
    WORK,
    app_lock,
    detached_options,
    muse_executable,
    require_idle_profile,
)
from provider import MODEL, config_path, configure, provider, snippet

HOST = "127.0.0.1"
PORT = 20233
BASE_URL = f"http://{HOST}:{PORT}"
PROFILE_ID = "muse-desktop"
os.umask(0o077)
for var in list(os.environ):
    if var.startswith("MUSE2API_"):
        os.environ.pop(var)
import httpx
import uvicorn
from museai.accounts.model import Account
from museai.app import create_app
from museai.config import Settings
from museai.drivers.base import DriverCapabilities, MuseDriver
from museai.drivers.browser.cdp import CDPError, CDPSession
from museai.drivers.browser.chromium import ChromiumProcess
from museai.drivers.browser.driver import BrowserDriver, _Tab
from museai.drivers.mock import MockDriver
from museai.errors import UpstreamAuthError, UpstreamError, UpstreamTimeout
from museai.upstream.muse import SITE
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse
from websockets.exceptions import ConnectionClosed

from media_chat import MediaChat
from media_links import Links

OPENCODE = shutil.which("opencode")
logging.getLogger("museai").setLevel(logging.CRITICAL)


class RelaySettings(Settings):
    @property
    def media_dir(self):
        return MEDIA


class LocalProfile:
    # Single, serialised browser session. No application cookie store.
    async def load(self):
        return [Account(id=PROFILE_ID, label="Chrome Muse")]

    async def save(self, accounts):
        pass


class PrivateChrome(ChromiumProcess):
    async def start(self):
        self.profile_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        require_idle_profile(self.profile_dir)
        # Let Chrome choose a free loopback port. Never attach to someone else's browser.
        marker = self.profile_dir / "DevToolsActivePort"
        previous = marker.read_bytes() if marker.is_file() else None
        self.proc = await asyncio.create_subprocess_exec(
            self.executable,
            f"--user-data-dir={self.profile_dir}",
            "--headless=new",
            "--remote-debugging-address=127.0.0.1",
            "--remote-debugging-port=0",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-background-networking",
            "--disable-sync",
            "--window-size=1440,2200",
            "about:blank",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            **({} if WINDOWS else {"start_new_session": True}),
        )
        for _ in range(200):
            if self.proc.returncode is not None:
                break
            if marker.is_file() and (
                WINDOWS or (self.profile_dir / "SingletonLock").is_symlink()
            ):
                current = marker.read_bytes()
                lines = current.decode("ascii", "replace").splitlines()
                owner = (
                    None
                    if WINDOWS
                    else os.readlink(self.profile_dir / "SingletonLock").rpartition(
                        "-"
                    )[2]
                )
                if (
                    current != previous
                    and (WINDOWS or owner == str(self.proc.pid))
                    and len(lines) == 2
                    and lines[0].isdigit()
                    and lines[1].startswith("/devtools/browser/")
                ):
                    self.port = int(lines[0])
                    url = f"ws://127.0.0.1:{self.port}{lines[1]}"
                    if WINDOWS and await self.browser_ws_url() != url:
                        await asyncio.sleep(0.1)
                        continue
                    if self.proc.returncode is None:
                        return url
            await asyncio.sleep(0.1)
        raise RuntimeError("Chrome khusus Muse gagal dibuka.")


class ProfileDriver(MediaChat, BrowserDriver):
    def __init__(self, settings, offline=False, links=None):
        super().__init__(settings)
        self.links = links if links is not None else Links()
        self.owns_links = links is None
        self.offline = offline
        self.signed_in = False

    async def startup(self):
        executable = await asyncio.to_thread(muse_executable)
        self._chromium = PrivateChrome(executable, 0, self.settings.profile_dir)
        try:
            self._browser = await CDPSession.connect(await self._chromium.start())
            tab = await self._tab(Account(id=PROFILE_ID))
            if not self.offline:
                # The same chat screen check used upstream, without sending a prompt.
                await self._new_thread(tab)
                self.signed_in = True
                VERIFIED.touch(mode=0o600)
        except UpstreamAuthError:
            await self.shutdown()
            VERIFIED.unlink(missing_ok=True)
            raise RuntimeError(
                "Chat Muse belum siap. Jalankan muse-openbot login, lalu cek akses chat."
            ) from None
        except UpstreamTimeout:
            await self.shutdown()
            raise RuntimeError(
                "Halaman Muse belum termuat. Cek koneksi lalu coba lagi."
            ) from None
        except BaseException:
            await self.shutdown()
            raise

    async def _open_tab(self, account, key=""):
        # Use the initial blank page of our verified, dedicated Chrome.
        pages = (await self._browser.send("Target.getTargets"))["targetInfos"]
        tid = next(
            (
                p["targetId"]
                for p in pages
                if p["type"] == "page"
                and p["url"] == "about:blank"
                and not p.get("attached")
            ),
            None,
        )
        if tid is None:
            tid = (
                await self._browser.send("Target.createTarget", {"url": "about:blank"})
            )["targetId"]
        session = await CDPSession.connect(
            f"ws://127.0.0.1:{self._chromium.port}/devtools/page/{tid}"
        )
        for domain in ("Page", "Runtime"):
            await session.send(domain + ".enable")
        return _Tab(account.id, "", tid, session, key=key or account.id)

    @property
    def alive(self):
        return bool(
            self._chromium
            and self._chromium.proc
            and self._chromium.proc.returncode is None
            and self._browser
            and not self._browser.closed
        )

    async def prepare_chat(self):
        # Never reload a healthy thread or submit anything during a local check.
        tab = await self._tab(Account(id=PROFILE_ID))
        ready = await tab.session.evaluate(
            "location.origin === 'https://muse.ai' && !!document.querySelector('textarea')",
            timeout=5,
        )
        if not ready:
            await self._new_thread(tab)
        self.signed_in = True

    async def shutdown(self):
        # Give our own Chrome time to flush the profile and release its singleton.
        if self.owns_links:
            await self.links.stop()
        proc = self._chromium.proc if self._chromium else None
        if (
            proc
            and proc.returncode is None
            and self._browser
            and not self._browser.closed
        ):
            with contextlib.suppress(Exception):
                await self._browser.send("Browser.close", timeout=3)
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(proc.wait(), 9)
        await super().shutdown()

    async def _close_tab(self, tab):
        self._tabs.pop(tab.key or tab.account_id, None)
        await tab.session.close()
        if self._browser and not self._browser.closed:
            with contextlib.suppress(Exception):
                await self._browser.send(
                    "Target.closeTarget", {"targetId": tab.target_id}
                )

    async def health(self):
        st = await super().health()
        st["signed_in"] = self.signed_in
        return st


class ChatBridge(MuseDriver):
    """One dedicated Chrome for the entire lifetime of the local Muse service."""

    name = "muse-local"
    capabilities = DriverCapabilities(chat=True, chat_images=True)

    def __init__(self, settings):
        self.settings = settings
        self.busy = asyncio.Lock()
        self.closing = False
        self.driver = None
        self.starts = 0
        self.watcher = None
        self.last_recovery = None
        self.links = Links()

    async def startup(self):
        async with self.busy:
            await self._connect()
            # Active grants survive restarting Muse. No listener without a grant.
            with contextlib.suppress(OSError):
                await self.links.start()

    async def _release(self):
        old, self.driver = self.driver, None
        if old is not None:
            await old.shutdown()

    async def shutdown(self):
        self.closing = True
        async with self.busy:
            await self._release()
            await self.links.stop()
        if self.watcher:
            self.watcher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.watcher

    async def _watch_exit(self, owner):
        # React to Chrome exiting. Don't poll the site or replay a user prompt.
        await owner._chromium.proc.wait()
        async with self.busy:
            if self.closing or self.driver is not owner:
                return
            await self._release()
            now = time.monotonic()
            if self.last_recovery is not None and now - self.last_recovery < 60:
                return  # Avoid a crash loop. The next request can reconnect.
            self.last_recovery = now
            try:
                await self._connect()
            except (RuntimeError, OSError, ConnectionClosed, UpstreamError):
                logging.getLogger(__name__).warning(
                    "Menunggu permintaan berikutnya untuk menyambung ulang Muse."
                )

    async def _connect(self):
        # Always called with busy held, before submitting any prompt.
        if self.closing:
            raise UpstreamError("Layanan Muse sedang berhenti.")
        if self.driver and self.driver.alive:
            try:
                await self.driver.prepare_chat()
                return self.driver
            except (CDPError, ConnectionClosed, OSError):
                pass
        await self._release()
        fresh = ProfileDriver(self.settings, links=self.links)
        try:
            await fresh.startup()
        except (RuntimeError, OSError, ConnectionClosed) as exc:
            raise UpstreamError(
                "Chrome Muse belum siap. Periksa layanan dengan muse-openbot check."
            ) from exc
        self.driver = fresh
        self.starts += 1
        self.watcher = asyncio.create_task(self._watch_exit(fresh))
        return fresh

    async def health(self):
        driver = self.driver
        live = bool(driver and driver.alive)
        tab = driver._tabs.get(PROFILE_ID) if live else None
        signed_in = live and driver.signed_in and VERIFIED.exists()
        return {
            "driver": self.name,
            "ok": not self.closing
            and signed_in
            and bool(tab and not tab.session.closed),
            "busy": self.busy.locked(),
            "login_checked": signed_in,
            "persistent": True,
            "browser_starts": self.starts,
            "browser_pid": driver._chromium.proc.pid if live else None,
            "tabs": sum(not t.session.closed for t in driver._tabs.values())
            if live
            else 0,
        }

    @contextlib.asynccontextmanager
    async def browser(self):
        async with self.busy:
            try:
                yield await self._connect()
            except UpstreamAuthError:
                VERIFIED.unlink(missing_ok=True)
                if self.driver:
                    self.driver.signed_in = False
                raise
            except (CDPError, ConnectionClosed, OSError) as exc:
                raise UpstreamError(
                    "Koneksi Chrome Muse terputus. Pesan tidak dikirim ulang otomatis."
                ) from exc

    async def chat_stream(self, account, req):
        async with (
            self.browser() as driver,
            contextlib.aclosing(driver.chat_stream(account, req)) as stream,
        ):
            async for text in stream:
                yield text


def login():
    require_idle_profile(PROFILE)
    PROFILE.mkdir(mode=0o700, exist_ok=True)
    print(
        "Masuk ke muse.ai di jendela khusus Muse. Setelah chat muncul, tutup jendela khusus Muse (di macOS gunakan Cmd+Q).",
        flush=True,
    )
    # Normal interactive Chrome. The user signs in directly on Muse without a debugging port.
    subprocess.run(
        [
            muse_executable(),
            f"--user-data-dir={PROFILE}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-sync",
            "--disable-background-mode",
            "--app=" + SITE + "/",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )


def application(settings, driver, key, offline):
    app = create_app(settings, driver=driver)
    app.state.services.pool.store = LocalProfile()
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[HOST, "localhost"])

    @app.middleware("http")
    async def private_api(request, call_next):
        path = request.url.path
        if request.headers.get("origin") or path not in {
            "/v1/chat/completions",
            "/v1/models",
            "/healthz",
            "/readyz",
            "/local/check",
            "/local/stop",
            "/local/identity",
        }:
            return JSONResponse({"error": "private"}, status_code=403)
        if path == "/local/identity":
            challenge = request.headers.get("x-muse-challenge", "")
            if len(challenge) != 64 or not challenge.isascii():
                return JSONResponse({}, status_code=400)
            return JSONResponse({"proof": identity(key, challenge)})
        if path != "/healthz" and not hmac.compare_digest(
            request.headers.get("authorization", "").encode(), b"Bearer " + key.encode()
        ):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        # Only accept inline images. The relay must never fetch URLs supplied
        # by the client or its chat transcript on the host's network.
        if request.method == "POST" and path == "/v1/chat/completions":
            try:
                payload = await request.json()
                for message in payload.get("messages", []):
                    parts = message.get("content")
                    if not isinstance(parts, list):
                        continue
                    for part in parts:
                        if part.get("type") not in ("image_url", "input_image"):
                            continue
                        ref = part.get("image_url")
                        if isinstance(ref, dict):
                            ref = ref.get("url")
                        if (
                            not isinstance(ref, str)
                            or not ref.startswith("data:image/")
                            or ";base64," not in ref
                        ):
                            return JSONResponse(
                                {"error": "Attach the image itself, not a remote URL."},
                                status_code=400,
                            )
            except (ValueError, TypeError, AttributeError):
                return JSONResponse({"error": "Invalid chat request"}, status_code=400)
        if offline and request.method != "GET":
            return JSONResponse({"error": "offline check"}, status_code=503)
        return await call_next(request)

    return app


def identity(key, challenge):
    return hmac.digest(
        key.encode(), b"muse-openbot:" + challenge.encode(), "sha256"
    ).hex()


def client(mock_config=None):
    if not OPENCODE:
        raise SystemExit("OpenCode CLI belum terpasang atau tidak ada di PATH.")
    env = dict(os.environ)
    if mock_config:
        for var in list(env):
            if var.startswith(("OPENCODE_", "XDG_", "MUSE_")):
                env.pop(var)
        tmp = mock_config.parent
        for sub in ("CONFIG", "STATE", "DATA", "CACHE"):
            env["XDG_" + sub + "_HOME"] = str(tmp / sub.lower())
        env.update(
            HOME=str(tmp), USERPROFILE=str(tmp), OPENCODE_CONFIG=str(mock_config)
        )
        cmd = [
            OPENCODE,
            "run",
            "--standalone",
            "-m",
            MODEL,
            "--title",
            "Muse local test",
            "MUSE_LOCAL_TEST",
        ]
        p = subprocess.run(
            cmd,
            check=False,
            cwd=tmp,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
        )
        if (
            p.returncode
            or "[mock:muse-chat]" not in p.stdout
            or "MUSE_LOCAL_TEST" not in p.stdout
        ):
            raise RuntimeError(
                "OpenCode test failed. Check OpenCode 2.x and run setup again."
            )
        print("OpenCode -> muse-chat -> respons simulasi OK", flush=True)
        return 0
    return subprocess.call(
        [OPENCODE, "mini", "--standalone", "-m", MODEL], env=env, cwd=WORK
    )


def run(mode, testdir=None):
    test = mode in ("mock", "blank")
    port = 0 if test else PORT
    offline = mode == "blank"
    settings = (Settings if test else RelaySettings)(
        _env_file=None,
        host=HOST,
        port=port,
        public_base=BASE_URL,
        data_dir=(testdir or STATE) / "data",
        browser_profile_dir=(testdir / "chrome" if test else PROFILE),
        keepalive_enabled=False,
        max_failover=0,
        driver="mock" if mode == "mock" else "browser",
    )
    key = settings.resolve_api_key()
    driver = (
        ChatBridge(settings)
        if mode == "bridge"
        else MockDriver()
        if mode == "mock"
        else ProfileDriver(settings, offline)
    )
    app = application(settings, driver, key, offline)
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=HOST,
            port=PORT,
            proxy_headers=False,
            access_log=False,
            log_level="error",
            lifespan="on",
            loop="asyncio",
            ws="none",
        )
    )
    if mode == "bridge":

        @app.post("/local/check")
        async def check_profile():
            if driver.busy.locked():
                return JSONResponse({"error": "busy"}, status_code=409)
            async with driver.browser() as browser:
                return {"signed_in": browser.signed_in}

        @app.post("/local/stop")
        async def stop_bridge():
            if driver.busy.locked():
                return JSONResponse({"error": "busy"}, status_code=409)
            driver.closing = True
            server.should_exit = True
            return {"closing": True}

    with socket.socket() as sock:
        if not WINDOWS:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, port))
            url = "http://" + HOST + ":" + str(sock.getsockname()[1])
        except OSError:
            raise SystemExit(
                f"Port {PORT} sedang dipakai. Layanan lain dibiarkan berjalan."
            )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(950):
                if server.started:
                    break
                if not thread.is_alive():
                    raise SystemExit("Server Muse belum siap.")
                time.sleep(0.1)
            if not server.started:
                raise SystemExit("Waktu mulai server habis.")
            with httpx.Client(base_url=url, trust_env=False, timeout=10) as h:
                assert h.get("/healthz").json()["ok"]
                assert h.get("/v1/models").status_code == 401
                identify(h, key)
                h.headers["Authorization"] = "Bearer " + key
                assert h.get("/admin/accounts").status_code == 403
                assert (
                    h.get(
                        "/v1/models", headers={"Origin": "https://example.org"}
                    ).status_code
                    == 403
                )
                assert h.get("/readyz").json()["driver"]["ok"]
                ids = {m["id"] for m in h.get("/v1/models").json()["data"]}
                assert {"muse-chat", "muse-image", "muse-video"} <= ids
                if mode == "mock":
                    invalid = {
                        "type": "image_url",
                        "image_url": {"url": "https://example.invalid/img.png"},
                    }
                    assert (
                        h.post(
                            "/v1/chat/completions",
                            json={"messages": [{"role": "user", "content": [invalid]}]},
                        ).status_code
                        == 400
                    )
                    r = h.post(
                        "/v1/chat/completions",
                        json={
                            "messages": [{"role": "user", "content": "test"}],
                            "model": "muse-chat",
                        },
                    )
                    assert (
                        "[mock:muse-chat]"
                        in r.json()["choices"][0]["message"]["content"]
                    )
                if offline:
                    print(
                        "Chrome khusus, tab kosong, server lokal, dan daftar model OK. Login belum diuji.",
                        flush=True,
                    )
                    return 0
            if mode in ("login", "check"):
                print(
                    "Chat Muse siap. Jalankan configure lalu on untuk menghubungkan OpenCode."
                )
                return 0
            if mode == "bridge":
                print(
                    "Muse aktif di " + BASE_URL + "/v1. Jalankan off untuk berhenti.",
                    flush=True,
                )
                while thread.is_alive():
                    thread.join(1)
                return 0
            if mode == "mock":
                config = testdir / "opencode.json"
                config.write_text(
                    json.dumps(
                        dict(
                            snippet(settings.key_file, url),
                            autoupdate=False,
                            agent={"title": {"disable": True}},
                        )
                    ),
                    encoding="utf-8",
                )
                return client(config)
            raise RuntimeError("Unknown mode")
        finally:
            server.should_exit = True
            thread.join(30)
            if thread.is_alive():
                raise RuntimeError("Server belum selesai berhenti.")


def identify(client, key):
    # Avoid sending our local credential to a process occupying the same port.
    challenge = secrets.token_hex(32)
    result = client.get("/local/identity", headers={"x-muse-challenge": challenge})
    if result.status_code != 200 or not hmac.compare_digest(
        result.json().get("proof", ""), identity(key, challenge)
    ):
        raise RuntimeError(
            "Port 20233 digunakan layanan lain. Tidak ada kunci yang dikirim."
        )


def use_running(mode):
    if mode not in ("chat", "check", "off", "on"):
        raise SystemExit(
            "Profil Muse sedang dipakai. Jalankan off dulu setelah chat selesai."
        )
    key = (STATE / "data" / "api_key").read_text(encoding="utf-8").strip()
    with httpx.Client(base_url=BASE_URL, trust_env=False, timeout=95) as h:
        identify(h, key)
        h.headers["Authorization"] = "Bearer " + key
        if mode in ("check", "off"):
            response = h.post("/local/" + ("stop" if mode == "off" else "check"))
            if response.status_code == 409:
                raise SystemExit("Muse sedang menjawab. Tunggu hingga selesai.")
            response.raise_for_status()
            if mode == "off":
                for _ in range(200):
                    with app_lock() as free:
                        if free:
                            print("Koneksi Muse berhenti.")
                            return 0
                    time.sleep(0.1)
                raise SystemExit("Muse masih menutup koneksi.")
            if not response.json().get("signed_in"):
                raise SystemExit("Periksa jaringan dan login Muse.")
        if not h.get("/readyz").raise_for_status().json()["driver"]["ok"]:
            raise SystemExit("Sesi Muse belum siap. Jalankan check.")
        if mode != "chat":
            print("Muse aktif. Satu sesi Chrome khusus siap dipakai.")
            return 0
    return client()


def start_background():
    if not VERIFIED.exists() or not PROFILE.is_dir():
        raise SystemExit("Jalankan login lalu configure terlebih dahulu.")
    allowed = (
        "HOME",
        "USER",
        "PATH",
        "TMPDIR",
        "TMP",
        "TEMP",
        "LANG",
        "LOCALAPPDATA",
        "APPDATA",
        "USERPROFILE",
        "SYSTEMROOT",
        "WINDIR",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMDATA",
        "PROGRAMW6432",
        "COMSPEC",
        "PATHEXT",
        "SYSTEMDRIVE",
        "HOMEDRIVE",
        "HOMEPATH",
        "MUSE_OPENBOT_HOME",
        "MUSE_OPENBOT_MEDIA",
        "MUSE_OPENBOT_LAN",
    )
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    proc = subprocess.Popen(
        [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "bridge.py"), "bridge"],
        cwd=STATE,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
        **detached_options(),
    )
    for _ in range(250):
        if proc.poll() is not None:
            raise SystemExit(
                "Muse belum aktif. Jalankan check untuk melihat penyebabnya."
            )
        time.sleep(0.4)
        if (STATE / "data" / "api_key").is_file():
            try:
                return use_running("on")
            except httpx.TransportError:
                pass
    raise SystemExit("Koneksi belum siap. Jalankan check sebelum mencoba lagi.")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "help"
    if mode != "bridge":
        os.environ.pop("MUSE_OPENBOT_LAN", None)
    if mode == "on" and len(sys.argv) == 4 and sys.argv[2] == "--lan":
        address = interface(sys.argv[3])
        with socket.socket() as probe:
            probe.bind((str(address.ip), 0))
        os.environ["MUSE_OPENBOT_LAN"] = str(address)
    elif len(sys.argv) != 2 or mode not in (
        "configure",
        "snippet",
        "test",
        "browser-test",
        "verify",
        "chat",
        "login",
        "check",
        "on",
        "off",
        "bridge",
    ):
        raise SystemExit("Gunakan help untuk melihat perintah.")
    if mode == "verify":
        import unittest

        suite = unittest.defaultTestLoader.discover(
            str(ROOT / "tests"), pattern="test_*.py"
        )
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        return 0 if result.wasSuccessful() else 1
    if mode in ("test", "browser-test"):
        with tempfile.TemporaryDirectory(prefix="selftest-", dir=STATE) as t:
            return run("mock" if mode == "test" else "blank", Path(t))
    if mode in ("configure", "snippet"):
        settings = RelaySettings(_env_file=None, data_dir=STATE / "data")
        if mode == "snippet":
            print(json.dumps(snippet(settings.key_file, BASE_URL), indent=2))
            return 0
        path = config_path()
        settings.resolve_api_key()
        configure(path, provider(settings.key_file, BASE_URL))
        return 0
    WORK.mkdir(exist_ok=True, mode=0o700)
    with app_lock() as free:
        if not free:
            if mode == "on" and len(sys.argv) > 2:
                raise SystemExit("Gunakan off sebelum mengubah alamat jaringan.")
            return use_running(mode)
        if mode == "off":
            print("Koneksi Muse sudah berhenti.")
            return 0
        if mode == "chat":
            raise SystemExit("Jalankan on sebelum chat.")
        if mode == "bridge" and not VERIFIED.exists():
            raise SystemExit("Jalankan login dahulu.")
        if mode == "check" and not PROFILE.is_dir():
            raise SystemExit("Belum ada profil Muse. Jalankan login.")
        if mode == "login":
            login()
        if mode != "on":
            return run(mode)
    return start_background()


if __name__ == "__main__":
    for sig in (signal.SIGTERM,) if WINDOWS else (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, signal.default_int_handler)
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
    except httpx.HTTPError:
        sys.exit("Koneksi ke layanan lokal Muse gagal. Jalankan check.")
