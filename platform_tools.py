"""OS-specific process handling. Never reuse the everyday browser profile."""

import contextlib
import os
import plistlib
import socket
import subprocess
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"
STATE = Path(os.environ["MUSE_OPENBOT_HOME"])
MEDIA = Path(os.environ.get("MUSE_OPENBOT_MEDIA") or STATE / "media")
if not STATE.is_absolute() or not MEDIA.is_absolute():
    raise SystemExit("Gunakan path absolut untuk data dan media.")
PROFILE = STATE / "chrome-muse"
VERIFIED = STATE / "profile-ready"
WORK = STATE / "work"


def windows_candidates(env):
    for channel in ("Chrome Beta", "Chrome"):
        for base in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            if env.get(base):
                yield (
                    Path(env[base]) / "Google" / channel / "Application" / "chrome.exe"
                )


def windows_chrome():
    shell = (
        Path(os.environ["SystemRoot"])
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    verify = """$ErrorActionPreference = 'Stop'
$s = Get-AuthenticodeSignature -LiteralPath $env:MUSE_EXE_TO_VERIFY
if ($s.Status -ne 'Valid' -or $s.SignerCertificate.GetNameInfo('SimpleName', $false) -ne 'Google LLC') {exit 1}
"""
    for exe in windows_candidates(os.environ):
        if not exe.is_file():
            continue
        if exe.is_symlink():
            raise RuntimeError("Chrome berupa symlink. Gunakan instalasi resmi Google.")
        result = subprocess.run(
            [str(shell), "-NoProfile", "-NonInteractive", "-Command", verify],
            check=False,
            env=dict(os.environ, MUSE_EXE_TO_VERIFY=str(exe)),
            timeout=35,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if result.returncode:
            raise RuntimeError("Tanda tangan Google Chrome tidak dapat diverifikasi.")
        return str(exe)
    raise RuntimeError("Pasang Google Chrome Beta atau Chrome untuk Windows.")


@contextlib.contextmanager
def app_lock():
    """Hold the lock until the browser and the API have both shut down."""
    with (STATE / "app.lock").open("a+b") as f:
        f.seek(0)
        try:
            if WINDOWS:
                import msvcrt

                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            import errno

            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            yield False
        else:
            try:
                yield True
            finally:
                if WINDOWS:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def detached_options():
    if WINDOWS:
        return {
            "creationflags": subprocess.DETACHED_PROCESS
            | subprocess.CREATE_NEW_PROCESS_GROUP
        }
    return {"start_new_session": True}


def muse_executable():
    if WINDOWS:
        return windows_chrome()
    if sys.platform != "darwin":
        raise RuntimeError("Diperlukan macOS atau Windows native.")
    return mac_chrome()


MUSE_APP = Path.home() / "Applications/Google Chrome Beta.app"
if not MUSE_APP.exists():
    MUSE_APP = Path("/Applications/Google Chrome Beta.app")
MUSE_BUNDLE = "com.google.Chrome.beta"


def mac_chrome():
    try:
        info = plistlib.loads((MUSE_APP / "Contents/Info.plist").read_bytes())
        if info.get("CFBundleIdentifier") != MUSE_BUNDLE or MUSE_APP.is_symlink():
            raise ValueError
        exe = MUSE_APP / "Contents/MacOS" / info["CFBundleExecutable"]
        if (
            exe.name != "Google Chrome Beta"
            or exe.is_symlink()
            or not exe.is_file()
            or not exe.resolve().is_relative_to(MUSE_APP.resolve())
            or not os.access(exe, os.X_OK)
        ):
            raise ValueError
        req = (
            '=anchor apple generic and identifier "'
            + MUSE_BUNDLE
            + '" and certificate leaf[subject.OU] = "EQHXZ8M8AV"'
        )
        subprocess.run(
            ["/usr/bin/codesign", "--verify", "--strict", "-R", req, str(MUSE_APP)],
            check=True,
            timeout=25,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return str(exe)
    except (
        KeyError,
        TypeError,
        ValueError,
        plistlib.InvalidFileException,
        OSError,
        subprocess.SubprocessError,
    ):
        raise RuntimeError(
            "Chrome Beta khusus Muse tidak tersedia atau tidak lolos verifikasi. Chrome pribadi tetap terpisah."
        ) from None


def require_idle_profile(profile):
    """Let Chrome handle its own abandoned lock. Never remove another process's lock."""
    if WINDOWS:
        return  # Chromium enforces the profile singleton via a named mutex.
    lock = profile / "SingletonLock"
    if not os.path.lexists(lock):
        return
    try:
        host, _, raw_pid = os.readlink(lock).rpartition("-")
        pid = int(raw_pid)
        if pid < 1 or host != socket.gethostname():
            raise ValueError
        os.kill(pid, 0)
    except FileNotFoundError:
        return
    except ProcessLookupError:
        # The same host no longer has that PID. Chrome validates its socket at startup.
        return
    except (ValueError, OSError, OverflowError):
        raise RuntimeError(
            "Pemilik profil Muse belum bisa dipastikan. Profil tidak diubah."
        ) from None
    raise RuntimeError(
        "Chrome khusus Muse masih berjalan. Keluar dari jendela Muse dulu, lalu coba lagi."
    )
