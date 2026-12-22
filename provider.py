"""Add one OpenCode provider. Preserve existing JSONC, comments and model defaults."""

import json
import os
import re
import secrets
import tempfile
from pathlib import Path

PROVIDER = "muse-opencode"
MODEL = PROVIDER + "/muse-chat"


def provider(key_file, url):
    return {
        "npm": "@ai-sdk/openai-compatible",
        "name": "Muse.ai",
        "options": {
            "apiKey": "{file:" + key_file.as_posix() + "}",
            "baseURL": url + "/v1",
            "timeout": 380000,
        },
        "models": {
            "muse-chat": {
                "name": "Muse Chat",
                "tool_call": False,
                "attachment": True,
                "modalities": {"input": ["text", "image"], "output": ["text"]},
            }
        },
    }


def snippet(key_file, url):
    return {"provider": {PROVIDER: provider(key_file, url)}}


def unique(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Duplicate key")
        result[name] = value
    return result


# Blank comments and trailing commas while preserving character offsets and strings.
TOKENS = re.compile(r'"(?:\\.|[^"\\])*"|//[^\r\n]*|/\*.*?\*/', re.DOTALL)


def parse(raw):
    clean = TOKENS.sub(lambda m: m[0] if m[0][0] == '"' else " " * len(m[0]), raw)
    clean = re.sub(
        r'"(?:\\.|[^"\\])*"|,(?=\s*[}\]])',
        lambda m: " " if m[0] == "," else m[0],
        clean,
    )
    obj = json.loads(clean, object_pairs_hook=unique)
    if not isinstance(obj, dict):
        raise TypeError("Expected a JSON object")
    return obj, clean


def merge(raw, item):
    obj, clean = parse(raw)
    if PROVIDER in obj.get("disabled_providers", []) or (
        "enabled_providers" in obj and PROVIDER not in obj["enabled_providers"]
    ):
        raise ValueError("Check provider filters")
    providers = obj.get("provider", {})
    if not isinstance(providers, dict):
        raise TypeError("Expected provider object")
    if PROVIDER in providers:
        if providers[PROVIDER] != item:
            raise ValueError("Provider conflict")
        return raw
    pos = clean.index("{") + 1
    if "provider" in obj:
        decoder = json.JSONDecoder()
        while True:
            pos += len(clean[pos:]) - len(clean[pos:].lstrip())
            key, end = decoder.raw_decode(clean, pos)
            pos = clean.index(":", end) + 1
            pos += len(clean[pos:]) - len(clean[pos:].lstrip())
            if key == "provider":
                pos += 1
                break
            _, end = decoder.raw_decode(clean, pos)
            pos = clean.index(",", end) + 1
        insertion = {PROVIDER: item}
        contents = providers
    else:
        insertion = {"provider": {PROVIDER: item}}
        contents = obj
    indent = "  " if "provider" in obj else ""
    block = "\n".join(
        indent + line for line in json.dumps(insertion, indent=2).splitlines()[1:-1]
    )
    out = (
        raw[:pos] + "\n" + block + ("," if contents else "") + "\n" + indent + raw[pos:]
    )
    expected = {**obj, "provider": {**providers, PROVIDER: item}}
    if parse(out)[0] != expected:
        raise ValueError("Unsafe merge")
    return out


def config_path():
    if any(
        os.environ.get(k)
        for k in ("OPENCODE_CONFIG", "OPENCODE_CONFIG_CONTENT", "OPENCODE_CONFIG_DIR")
    ):
        raise SystemExit(
            "Konfigurasi khusus OpenCode terdeteksi. Gabungkan hasil snippet secara manual."
        )
    folder = (
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "opencode"
    )
    paths = [folder / n for n in ("opencode.jsonc", "opencode.json", "config.json")]
    existing = [p for p in paths if os.path.lexists(p)]
    if len(existing) > 1 or any(
        p.is_symlink() or not p.is_file() or p.name == "config.json" for p in existing
    ):
        raise SystemExit(
            "Konfigurasi ganda, lama atau symlink. Gabungkan hasil snippet secara manual."
        )
    return existing[0] if existing else paths[0]


def configure(path, item):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink():
        raise SystemExit("Symlink tidak diubah.")
    old = path.read_bytes() if path.exists() else None
    try:
        if old is None:
            new = (
                json.dumps(
                    {
                        "$schema": "https://opencode.ai/config.json",
                        "provider": {PROVIDER: item},
                    },
                    indent=2,
                )
                + "\n"
            ).encode()
        else:
            encoding = "utf-8-sig" if old.startswith(b"\xef\xbb\xbf") else "utf-8"
            new = merge(old.decode(encoding), item).encode(encoding)
    except (ValueError, TypeError, IndexError):
        raise SystemExit(
            "Konfigurasi tidak diubah. Periksa JSON, filter, atau provider muse-opencode yang sudah ada. Gunakan snippet."
        ) from None
    if old == new:
        print("Muse Chat sudah terdaftar. Tidak ada perubahan.")
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        out.write(new)
    try:
        if old is not None:
            backup = path.with_name(
                path.name + ".muse-" + secrets.token_hex(5) + ".bak"
            )
            with backup.open("xb") as target:
                target.write(old)
            print("Cadangan lokal:", backup)
            if path.is_symlink() or path.read_bytes() != old:
                raise SystemExit("Konfigurasi berubah saat diproses. Coba lagi.")
            os.replace(tmp, path)
        else:
            with path.open("xb") as target:
                target.write(new)
    finally:
        tmp.unlink(missing_ok=True)
    print("Muse Chat ditambahkan ke", path)
