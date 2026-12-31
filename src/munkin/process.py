"""The name of the process on macOS, where Activity Monitor shows the file that runs: "python3.14" for every Python program.

So munkin starts itself again with a copy of the interpreter that has its name. The process and the terminal stay the same.
Whatever goes wrong, it goes on with the interpreter it has.
"""
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

NAME, DONE = "munkin", "MUNKIN_RENAMED"
CACHE = Path.home() / "Library" / "Caches" / "munkin" / "runtime"
CHECK_SECONDS = 20


def interpreter() -> Path:
    # That of Homebrew and python.org only starts this one, and would hide our name again
    inside = Path(sys.base_prefix, "Resources", "Python.app", "Contents", "MacOS", "Python")
    return inside if inside.exists() else Path(sys.executable).resolve()


def build(home: Path, real: Path) -> None:
    """A virtual environment with the same packages. Made next to its place first, as another munkin may start as well."""
    version = f"python{sys.version_info.major}.{sys.version_info.minor}"
    draft = home.with_name(f"{home.name}.{os.getpid()}")
    try:
        (draft / "bin").mkdir(parents=True)
        (draft / "lib").mkdir()
        shutil.copy2(real, draft / "bin" / NAME)
        if "Python.app" in real.parts:
            # Signed together with its app, and macOS ends it at once anywhere else. The copy gets a signature of this computer
            subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", draft / "bin" / NAME],
                           check=True, timeout=CHECK_SECONDS, capture_output=True)
        (draft / "lib" / version).symlink_to(Path(sys.prefix, "lib", version))
        for library in Path(sys.base_prefix, "lib").glob("libpython*.dylib"):
            (draft / "lib" / library.name).symlink_to(library)
        (draft / "pyvenv.cfg").write_text(f"home = {Path(sys.base_prefix, 'bin')}\n")
        subprocess.run([draft / "bin" / NAME, "-P", "-c", "import munkin.app"], check=True, timeout=CHECK_SECONDS, capture_output=True)
        try:
            draft.rename(home)
        except OSError:
            if not home.exists():
                raise
    finally:
        shutil.rmtree(draft, ignore_errors=True)


def clean(cache: Path, home: Path) -> None:
    """Takes away the copies for environments that are gone, and older ones for this one."""
    here = Path(sys.prefix, "lib").resolve()
    for other in cache.iterdir():
        # Those with a dot are being made
        if other == home or "." in other.name or not (other / "pyvenv.cfg").exists():
            continue
        links = [link for link in (other / "lib").glob("python*") if link.is_symlink()]
        if all(not link.exists() or link.resolve().parent == here for link in links):
            shutil.rmtree(other, ignore_errors=True)


def rename(cache: Path = CACHE) -> None:
    if sys.platform != "darwin" or os.environ.pop(DONE, None):
        return
    try:
        real = interpreter()
        about = real.stat()
        key = hashlib.sha256(f"{real}|{about.st_mtime_ns}|{about.st_size}|{sys.prefix}".encode()).hexdigest()[:16]
        home = cache / key
        if not (home / "bin" / NAME).exists():
            build(home, real)
            clean(cache, home)
        program = str(home / "bin" / NAME)
        # -P: a file in the current folder must not stand in for one of ours
        os.execve(program, [program, "-P", "-m", "munkin"], os.environ | {DONE: "1"})
    except (OSError, ValueError, subprocess.SubprocessError):
        return
