"""Return expiring download links for Muse assistant outputs in the chat stream."""

import asyncio
import contextlib
import hashlib
import json
import os
import re
import secrets
import time
from urllib.parse import urlsplit

from museai.drivers.browser import dom
from museai.drivers.browser.cdp import CDPError
from museai.errors import Muse2APIError, UpstreamError, UpstreamTimeout

import media_links as ml

# Only consider media in explicit assistant output rows after the latest user.
# An animated video is often represented solely by an img poster until opened.
ROWS = r"""()=>{
  const rows=[...document.querySelectorAll('[data-message-item][data-message-id]')];
  const last=rows.findLastIndex(e=>e.dataset.messageRole==='user');
  const user=rows[last]?.dataset.messageId || '';
  const cards=[];
  if(last>=0) for(const row of rows.slice(last+1)){
    if(row.dataset.messageRole!=='assistant' || row.dataset.messageSide!=='agent') continue;
    const nodes=row.querySelectorAll('[data-testid^="hatch-chat-attachment-presentation-"]');
    nodes.forEach((e,i)=>{
      const video=e.dataset.testid.endsWith('-video') || e.querySelector('[data-hatch-video-wrapper],video');
      const image=/-(image|picture|photo)$/.test(e.dataset.testid) || e.querySelector('img[data-hatch-thread-media],[data-hatch-thread-media] img');
      if(!video && !image) return;
      cards.push({id:row.dataset.messageId+'_'+i,kind:video?'video':'image',el:e});
    });
  }
  return {user,cards};
}"""
SNAP = (
    "(()=>{const {user,cards}=("
    + ROWS
    + ")(); return {user,cards:cards.map(({id,kind})=>({id,kind}))}})()"
)
OPEN = r"""(user,id,kind)=>{
  const current=(@ROWS@)();
  const item=current.cards.find(c=>c.id===id && c.kind===kind);
  if(!item || current.user!==user || document.querySelector('[role=dialog]')) return null;
  const e=item.el;
  const m=e.querySelector(kind==='video'?'video':'img');
  const src=m && (m.currentSrc||m.src);
  const w=m && (m.videoWidth||m.naturalWidth);
  const h=m && (m.videoHeight||m.naturalHeight);
  const inline=src && w && h ? {src,w,h} : null;
  const op=e.querySelector('[data-hatch-video-wrapper],[data-hatch-thread-media][role=button],[role=button][aria-label^="Open " i]');
  if(op) op.click();
  return {opened:!!op,inline};
}"""
VIEW = r"""kind=>{
  const d=document.querySelector('[role=dialog]');
  if(!d) return null;
  const media=[...d.querySelectorAll(kind==='video'?'video':'img')].map(m=>{
    const src=m.currentSrc||m.src;
    const w=m.videoWidth||m.naturalWidth, h=m.videoHeight||m.naturalHeight;
    if(kind==='video' && w && h)m.pause();
    return {src,w,h};
  }).filter(m=>m.src && m.w && m.h && Math.max(m.w,m.h)>=128);
  return media.sort((a,b)=>b.w*b.h-a.w*a.h)[0]||null;
}"""
CLOSE = (
    """document.querySelector('[role=dialog] button[aria-label="Close" i]')?.click()"""
)
MEDIA = re.compile(
    r"\b(?:video|foto|gambar|image|photo|animation|animasi|render|mp4|png|jpeg|jpg|klip|clip|poster|ilustrasi|visual|footage|thumbnail|foto)(?:s|nya|in)?\b",
    re.IGNORECASE,
)
ACTION = re.compile(
    r"\b(?:bikin\w*|buat\w*|generate\w*|create\w*|make|kirim\w*|send|unduh|download|show|tampil\w*|mana|render\w*|jadi\w*|edit\w*|animat\w*|cetak|hasil\w*|upload|produce|please draw|draw)\b",
    re.IGNORECASE,
)
CLAIM = re.compile(
    r"\b(?:kelar|selesai|sudah jadi|ini (?:dia|hasil\w*|video\w*|gambar\w*|foto\w*)|berikut|done|here.s|here is|ready|attached|generating|rendering|sedang (?:di)?(?:buat|bikin|render))\b",
    re.IGNORECASE,
)
LOCAL = re.compile(
    r"http://(?:\d{1,3}\.){3}\d{1,3}:20234/m/[A-Za-z0-9_-]{32}/[A-Za-z0-9_.-]+"
)


def canonical(value):
    p = urlsplit(value)
    if (
        p.scheme == "https"
        and p.netloc == "muse.ai"
        and re.fullmatch(
            r"/thread/[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}",
            p.path.rstrip("/"),
        )
    ):
        return "https://muse.ai" + p.path.rstrip("/")
    return ""


def extension(data, kind):
    if kind == "video":
        if data[4:8] == b"ftyp" and data[8:12] not in (
            b"avif",
            b"avis",
            b"heic",
            b"mif1",
        ):
            return ".mov" if data[8:12] == b"qt  " else ".mp4"
        if data.startswith(b"\x1aE\xdf\xa3") and b"webm" in data[:80]:
            return ".webm"
    elif kind == "image":
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            return ".png"
        if data.startswith(b"\xff\xd8\xff"):
            return ".jpg"
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return ".webp"
        if data[:6] in (b"GIF89a", b"GIF87a"):
            return ".gif"
        if data[4:12] in (b"ftypavif", b"ftypavis"):
            return ".avif"
    raise ValueError("Unsupported media, empty file or thumbnail instead of video")


async def capture(driver, tab, user, card):
    args = ",".join(map(json.dumps, (user, card["id"], card["kind"])))
    kind = card["kind"]
    state = await tab.session.evaluate(
        "(" + OPEN.replace("@ROWS@", ROWS) + ")(" + args + ")"
    )
    if not state:
        raise ValueError("Card changed")
    try:
        original = None
        if state["opened"]:
            for _ in range(360 if kind == "video" else 80):
                await asyncio.sleep(0.5)
                original = await tab.session.evaluate(
                    "(" + VIEW + ")(" + json.dumps(kind) + ")"
                )
                if original:
                    break
        media = original or state["inline"]
        if not media or not media["src"].startswith(
            ("blob:https://muse.ai/", "https://muse.ai/", "data:image/")
        ):
            raise ValueError("Media source not ready")
        result = await asyncio.wait_for(driver._download(tab, media, kind), timeout=90)
        return result.data, extension(result.data, kind)
    finally:
        if state["opened"]:
            with contextlib.suppress(Exception):
                await tab.session.evaluate(CLOSE)
                await asyncio.sleep(0.35)


def save(data, kind, ext):
    if not ml.volume_ok() or not ml.MEDIA.is_dir() or ml.MEDIA.is_symlink():
        raise OSError("Media directory unavailable")
    # Reissuing a download must not duplicate a large completed render.
    for old in ml.MEDIA.glob("*" + ext):
        if (
            not old.is_symlink()
            and old.is_file()
            and ml.FILENAME.fullmatch(old.name)
            and old.stat().st_size == len(data)
        ):
            with old.open("rb") as source:
                if (
                    hashlib.file_digest(source, "sha256").digest()
                    == hashlib.sha256(data).digest()
                ):
                    return old
    path = ml.MEDIA / ("Muse-" + kind + "-" + secrets.token_hex(9) + ext)
    with path.open("xb") as f:
        f.write(data)
    if path.stat().st_size != len(data):
        raise OSError("Incomplete file")
    return path


def index_file(thread, user, card):
    # A private lookup key, scoped to one source message and attachment.
    if not thread or canonical(thread) != thread or not user or not card.get("id"):
        return None
    key = json.dumps([thread, user, card["id"], card["kind"]]).encode()
    return ml.STATE / "media-index" / (hashlib.sha256(key).hexdigest() + ".json")


def remember_file(thread, user, card, path, digest):
    index = index_file(thread, user, card)
    if not index:
        return
    index.parent.mkdir(mode=0o700, exist_ok=True)
    temp = index.with_suffix("." + secrets.token_hex(8) + ".tmp")
    try:
        with temp.open("x") as f:
            json.dump(
                {
                    "file": path.name,
                    "digest": digest.hex(),
                    "size": path.stat().st_size,
                },
                f,
            )
        os.replace(temp, index)
    finally:
        temp.unlink(missing_ok=True)


def completed_file(thread, user, card):
    index = index_file(thread, user, card)
    if not index or not index.is_file():
        return None
    try:
        item = json.loads(index.read_text())
        if not ml.FILENAME.fullmatch(item["file"]) or not ml.volume_ok():
            return None
        path = ml.MEDIA / item["file"]
        if (
            path.is_symlink()
            or ml.MEDIA.is_symlink()
            or not path.is_file()
            or path.stat().st_size != item["size"]
            or not ml.MIMES.get(path.suffix, "").startswith(card["kind"] + "/")
        ):
            return None
        with path.open("rb") as src:
            digest = hashlib.file_digest(src, "sha256").digest()
        if digest.hex() == item["digest"]:
            return path, digest
    except (OSError, ValueError, KeyError, TypeError):
        return None


async def deliver(driver, tab, current, thread, req):
    seen = set()
    sent = failed = 0
    for card in current["cards"]:
        if req.cancel and req.cancel.is_set():
            return
        try:
            cached = await asyncio.to_thread(
                completed_file, thread, current["user"], card
            )
            if cached:
                path, digest = cached
                ext = path.suffix
            else:
                data, ext = await capture(driver, tab, current["user"], card)
                digest = hashlib.sha256(data).digest()
                if req.cancel and req.cancel.is_set():
                    return
                path = await asyncio.to_thread(save, data, card["kind"], ext)
                del data
                with contextlib.suppress(OSError):
                    await asyncio.to_thread(
                        remember_file, thread, current["user"], card, path, digest
                    )
            if digest in seen:
                continue
            seen.add(digest)
            if req.cancel and req.cancel.is_set():
                return
            link = await driver.links.publish(path)
            if not link:
                raise OSError("No media listener")
            label = "Video" if card["kind"] == "video" else "Gambar"
            sent += 1
            yield f"\n\n[Unduh {label.lower()} {ext[1:].upper()} · 24 jam]({link}?download=1)"
            yield f"\n\n[Lihat {label.lower()}]({link})"
        except (OSError, ValueError, RuntimeError, Muse2APIError, KeyError, TypeError):
            failed += 1
    if sent:
        yield (
            "\n\nTautan hanya bisa dibuka di komputer yang menjalankan Muse."
            if driver.links.address.ip.is_loopback
            else "\n\nTautan berlaku di jaringan lokal yang sama."
        )
    if failed or not current["cards"]:
        yield "\n\n" + (
            "Sebagian tautan file belum tersedia."
            if sent
            else "Tautan file langsung belum tersedia."
        )
    if thread:
        yield f"\n\n[Buka di Muse]({thread})"


def requested_thread(text):
    # Explicit retrieval only. Never browse arbitrary links or follow redirects to look up files.
    match = re.search(
        r"(?i)(?:^|\n)\s*ambil hasil muse\s+(https://muse\.ai/thread/[a-f0-9-]{36}/?)\s*$",
        text,
    )
    return canonical(match.group(1)) if match else ""


class MediaChat:
    async def completed_media(self, account, req, thread):
        # Read the existing assistant result with the same capture path as a new
        # reply. Keep the live conversation untouched. Never submit a prompt.
        if not thread or thread != canonical(thread):
            raise ValueError("Invalid thread")
        tab = await self._open_tab(account, key="media-" + secrets.token_hex(8))
        try:
            await tab.session.send("Page.navigate", {"url": thread})
            deadline = time.monotonic() + 35
            last = None
            stable = 0
            while time.monotonic() < deadline:
                if req.cancel and req.cancel.is_set():
                    return
                await asyncio.sleep(0.4)
                try:
                    if canonical(await self._href(tab)) != thread:
                        continue
                    current = await tab.session.evaluate(SNAP)
                except CDPError:
                    continue
                if current and current["cards"]:
                    stable = stable + 1 if current == last else 0
                    last = current
                    if stable >= 5 and canonical(await self._href(tab)) == thread:
                        async for part in deliver(self, tab, current, thread, req):
                            yield part
                        return
            yield f"Belum ada file yang bisa diambil dari balasan terakhir. [Buka di Muse]({thread})"
        finally:
            await self._close_tab(tab)

    async def _send(self, tab, prompt):
        self._before = await tab.session.evaluate(SNAP)
        # Never relay our LAN download handles in a replayed transcript.
        await super()._send(tab, LOCAL.sub("[file lokal]", prompt))

    async def chat_stream(self, account, req):
        latest = next(
            (s for role, s in reversed(req.turns) if role == "user"), req.prompt
        )
        thread = requested_thread(latest)
        if not thread and latest.strip().lower().startswith("ambil hasil muse"):
            yield "Kirim satu baris berisi ambil hasil muse diikuti URL thread Muse lengkap."
            return
        if thread:
            async with contextlib.aclosing(
                self.completed_media(account, req, thread)
            ) as media:
                async for part in media:
                    yield part
            return
        tab, base = await self._begin_chat(account, req)
        before = self._before
        last_user = latest[-2400:]
        expect = bool(MEDIA.search(last_user) and ACTION.search(last_user))
        start = changed = time.monotonic()
        emitted = ""
        previous = None
        complete = False
        try:
            while True:
                if req.cancel and req.cancel.is_set():
                    return
                await asyncio.sleep(0.24 if not emitted else 0.35)
                st = await self._state(tab)
                now = time.monotonic()
                current = await tab.session.evaluate(SNAP)
                fresh = current["user"] and current["user"] != before["user"]
                if not fresh:
                    current["cards"] = []
                cards = current["cards"]
                text = st.get("lastText", "")
                if st.get("agentCount", 0) <= base.get(
                    "agentCount", 0
                ) and text == base.get("lastText", ""):
                    text = ""
                if text and text != emitted:
                    delta = (
                        text[len(emitted) :]
                        if text.startswith(emitted)
                        else ("\n\n" if emitted else "") + text
                    )
                    emitted = text
                    yield delta
                key = (text, cards, st.get("generating"))
                if key != previous:
                    previous = key
                    changed = now
                claim = bool(MEDIA.search(emitted) and CLAIM.search(emitted))
                waiting = bool(expect or claim or cards)
                elapsed = now - start
                if not (emitted or cards):
                    if elapsed > 15 and any(
                        h in st.get("tail", "") for h in dom.STALL_HINTS
                    ):
                        raise UpstreamTimeout("upstream workspace is stuck connecting")
                    if elapsed > req.first_token_timeout and not waiting:
                        raise UpstreamTimeout("no first token from assistant")
                    if elapsed < req.timeout:
                        continue
                settle = 1.5 if cards else (9 if waiting else 1.1)
                if elapsed < req.timeout and (
                    now - changed < settle or st.get("generating")
                ):
                    continue
                if not (emitted or cards or waiting):
                    raise UpstreamTimeout("assistant reply timed out")
                thread = canonical(await self._href(tab))
                if waiting and not thread:
                    for _ in range(8):
                        await asyncio.sleep(0.25)
                        thread = canonical(await self._href(tab))
                        if thread:
                            break
                if waiting:
                    async for part in deliver(self, tab, current, thread, req):
                        yield part
                self._save_hot(tab, account, req, thread)
                complete = True
                return
        except CDPError as exc:
            await self._close_tab(tab)
            raise UpstreamError("Muse browser disconnected") from exc
        finally:
            if not complete:
                self._forget(tab)
