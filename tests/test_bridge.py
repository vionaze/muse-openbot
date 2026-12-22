"""Offline checks. Never use the real provider config, browser, or link directory."""

import json
import os
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
from unittest.mock import patch

import httpx

import media_chat as mc
import media_links as ml
import platform_tools as pt
from provider import PROVIDER, configure, merge, parse, provider

THREAD = "https://muse.ai/thread/00000000-0000-0000-0000-000000000001"


class Config(unittest.TestCase):
    def setUp(self):
        self.item = provider(
            PureWindowsPath(r"C:\Users\My Account\Local\data\api_key"),
            "http://127.0.0.1:20233",
        )

    def test_windows_key_reference(self):
        self.assertEqual(
            self.item["options"]["apiKey"],
            "{file:C:/Users/My Account/Local/data/api_key}",
        )
        self.assertFalse(self.item["models"]["muse-chat"]["tool_call"])

    def test_existing_jsonc(self):
        raw = """{
          // Use my other default
          "model":"other/stay",
          "x":{"provider":"https://example.org/a/*text*/,}"},
          "provider": /* my list */ {"other": {"x":[1,2,]},},
        }"""
        new = merge(raw, self.item)
        self.assertIn("// Use my other default", new)
        self.assertIn("/* my list */", new)
        self.assertEqual(merge(new, self.item), new)
        data = parse(new)[0]
        self.assertEqual(data["model"], "other/stay")
        self.assertEqual(data["provider"]["other"], {"x": [1, 2]})
        self.assertEqual(data["provider"][PROVIDER], self.item)

    def test_no_provider(self):
        for raw in ("{}", '{"provider":{}}', '{"model":"abc/xyz"}', "{/*empty*/}"):
            self.assertEqual(
                parse(merge(raw, self.item))[0]["provider"][PROVIDER], self.item
            )

    def test_unsafe(self):
        for raw in (
            '{"provider":4}',
            '{"provider":{"muse-opencode":{}}}',
            '{"provider":{},"provider":{}}',
            '{"enabled_providers":["other"]}',
            '{"disabled_providers":["muse-opencode"]}',
            '{"broken":',
        ):
            with self.assertRaises((ValueError, TypeError)):
                merge(raw, self.item)

    def test_file_backup_and_repeat(self):
        with tempfile.TemporaryDirectory(dir=pt.STATE) as tmp:
            target = Path(tmp) / "opencode.jsonc"
            before = b'\xef\xbb\xbf{"model":"old/default"}'
            target.write_bytes(before)
            with patch("builtins.print"):
                configure(target, self.item)
                configure(target, self.item)
            self.assertEqual(
                [p.read_bytes() for p in Path(tmp).glob("*.bak")], [before]
            )
            self.assertEqual(json.loads(target.read_bytes())["model"], "old/default")
            with self.assertRaises(SystemExit):
                configure(target, {"name": "conflict"})
            self.assertEqual(
                json.loads(target.read_bytes())["provider"][PROVIDER], self.item
            )


class Platform(unittest.TestCase):
    def test_single_instance(self):
        with (
            tempfile.TemporaryDirectory(dir=pt.STATE) as tmp,
            patch.object(pt, "STATE", Path(tmp)),
        ):
            with pt.app_lock() as first, pt.app_lock() as second:
                self.assertTrue(first)
                self.assertFalse(second)
            with pt.app_lock() as third:
                self.assertTrue(third)

    def test_windows_paths(self):
        choices = list(
            pt.windows_candidates({"ProgramFiles": "PF", "LOCALAPPDATA": "Local App"})
        )
        self.assertEqual(
            choices[0].as_posix(), "PF/Google/Chrome Beta/Application/chrome.exe"
        )
        self.assertEqual(
            choices[-1].as_posix(), "Local App/Google/Chrome/Application/chrome.exe"
        )

    def test_windows_signature_required(self):
        with (
            tempfile.TemporaryDirectory(dir=pt.STATE) as tmp,
            patch.dict(os.environ, {"SystemRoot": tmp}),
        ):
            exe = Path(tmp) / "chrome.exe"
            exe.touch()
            with (
                patch.object(pt, "windows_candidates", return_value=[exe]),
                patch.object(subprocess, "run") as run,
            ):
                run.return_value.returncode = 1
                with self.assertRaises(RuntimeError):
                    pt.windows_chrome()
                run.return_value.returncode = 0
                self.assertEqual(pt.windows_chrome(), str(exe))
                self.assertIn("Get-AuthenticodeSignature", run.call_args.args[0][-1])
                self.assertEqual(
                    run.call_args.kwargs["env"]["MUSE_EXE_TO_VERIFY"], str(exe)
                )

    def test_lan_address(self):
        self.assertTrue(ml.interface().ip.is_loopback)
        self.assertEqual(
            str(ml.interface("192.168.50.11/24").network), "192.168.50.0/24"
        )
        for address in (
            "0.0.0.0/0",
            "127.0.0.1/8",
            "192.168.50.0/24",
            "192.168.50.11",
            "1.1.1.1/24",
            "10.1.2.3/8",
            "::1/64",
        ):
            with self.assertRaises(ValueError):
                ml.interface(address)


class Media(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory(dir=pt.STATE)))
        self.enterContext(
            patch.multiple(ml, STATE=tmp, MEDIA=tmp / "media", GRANTS=tmp / "grants")
        )
        self.enterContext(patch.dict(os.environ, {"MUSE_OPENBOT_LAN": ""}))
        ml.MEDIA.mkdir()
        self.path = ml.MEDIA / "demo.mp4"
        self.data = b"\x00\x00\x00\x18ftypisomtest"
        self.path.write_bytes(self.data)

    def test_source(self):
        self.assertEqual(mc.requested_thread("ambil hasil muse " + THREAD), THREAD)
        self.assertEqual(
            mc.requested_thread("Header\nambil hasil muse " + THREAD), THREAD
        )
        for bad in (
            "https://example.org/" + THREAD,
            THREAD + "/extra",
            THREAD.replace("muse.ai", "muse.ai.example.org"),
        ):
            self.assertFalse(mc.requested_thread("ambil hasil muse " + bad))
        self.assertEqual(mc.extension(self.data, "video"), ".mp4")
        with self.assertRaises(ValueError):
            mc.extension(b"\x89PNG\r\n\x1a\n", "video")
        with self.assertRaises(ValueError):
            ml.grant(ml.STATE / "outside.mp4")

    async def test_download_and_expiry(self):
        server = ml.Links()
        server.address = ml.interface()
        path, expiry = ml.grant(self.path)
        transport = httpx.ASGITransport(app=server.handle, client=("127.0.0.1", 8000))
        async with httpx.AsyncClient(
            transport=transport, base_url=f"http://127.0.0.1:{ml.PORT}"
        ) as c:
            self.assertEqual((await c.get(path)).content, self.data)
            self.assertIn(
                "attachment",
                (await c.head(path + "?download=1")).headers["content-disposition"],
            )
            partial = await c.get(path, headers={"range": "bytes=4-7"})
            self.assertEqual(partial.status_code, 206)
            self.assertEqual(partial.content, b"ftyp")
            for bad in (path.replace("demo.mp4", "other.mp4"), path + "x", "/"):
                self.assertEqual((await c.get(bad)).status_code, 404)
            self.assertEqual(
                (await c.get(path, headers={"host": "other"})).status_code, 404
            )
            with patch.object(ml.time, "time", return_value=expiry + 1):
                self.assertEqual((await c.get(path)).status_code, 404)

    async def test_chat_to_listener(self):
        # Use a cached card, not a live Muse account or any fixed production port.
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with patch.object(ml, "PORT", port):
            links = ml.Links()
            card = {"kind": "video", "id": "test"}
            import hashlib

            mc.remember_file(
                THREAD, "user", card, self.path, hashlib.sha256(self.data).digest()
            )
            try:
                result = "".join(
                    [
                        d
                        async for d in mc.deliver(
                            SimpleNamespace(links=links),
                            None,
                            {"user": "user", "cards": [card]},
                            THREAD,
                            SimpleNamespace(cancel=None),
                        )
                    ]
                )
                self.assertIn("[Unduh video MP4", result)
                self.assertIn("[Buka di Muse]", result)
                url = result.split("](")[1].split(")")[0]
                async with httpx.AsyncClient(trust_env=False) as c:
                    self.assertEqual((await c.get(url)).content, self.data)
                    self.path.write_bytes(b"changed")
                    self.assertEqual((await c.get(url)).status_code, 404)
            finally:
                await links.stop()
