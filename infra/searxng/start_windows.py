"""Run the pinned upstream SearXNG app on Windows without Docker or WSL."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
from urllib.request import urlretrieve
from zipfile import ZipFile

from dotenv import dotenv_values, set_key
from secrets import token_urlsafe

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / ".venv"
REVISION = "a7163d091"
RELEASE = "2026.11.23"
ARCHIVE_NAME = f"searxng-{REVISION}"
SHA256 = "ab429c0d67d2755c740fb652945617ae93c87d4d1e7fcd91fa9ca93344689be0"
SOURCE = LOCAL / ARCHIVE_NAME
RUNTIME = LOCAL / "searxng-runtime"
PYTHON = RUNTIME / "Scripts" / "python.exe"


def install():
    archive = LOCAL / f"{ARCHIVE_NAME}.zip"
    if not archive.exists():
        urlretrieve(f"https://codeload.github.com/searxng/searxng/zip/{REVISION}", archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"Unexpected archive hash. Remove {archive.name} from .venv and retry.")
    with ZipFile(archive) as bundle:
        # Runtime files only. The upstream archive has Linux templates with colons in their names.
        bundle.extractall(LOCAL, members=[name for name in bundle.namelist()
                         if name.startswith(f"{ARCHIVE_NAME}/searx/") or name == f"{ARCHIVE_NAME}/requirements.txt"])
    # Valkey is disabled. Defer its POSIX-only diagnostic import, which only runs on connection failure.
    adapter = SOURCE / "searx" / "valkeydb.py"
    original = adapter.read_text(encoding="utf-8")
    updated = original.replace("import pwd\n", "").replace(
        "        _pw = pwd.getpwuid(os.getuid())", "        import pwd\n\n        _pw = pwd.getpwuid(os.getuid())"
    )
    adapter.write_text(updated, encoding="utf-8")
    # Archive checkouts have no upstream Git metadata. Use SearXNG's frozen-metadata interface.
    (SOURCE / "searx" / "version_frozen.py").write_text(
        f'VERSION_STRING = "{RELEASE}+{REVISION}"\n'
        f'VERSION_TAG = "{RELEASE}"\n'
        f'DOCKER_TAG = "{RELEASE}-{REVISION}"\n'
        'GIT_URL = "https://github.com/searxng/searxng"\nGIT_BRANCH = "master"\n',
        encoding="utf-8",
    )
    if not PYTHON.exists():
        import venv
        venv.create(RUNTIME, with_pip=True)
    subprocess.run([str(PYTHON), "-m", "pip", "install", "-r", str(SOURCE / "requirements.txt"),
                    "waitress==3.0.2"], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="Install or repair the pinned local runtime first")
    args = parser.parse_args()
    if args.install:
        install()
    if not PYTHON.exists() or not (SOURCE / "searx" / "webapp.py").exists():
        parser.error("Run with --install first.")
    env_path = ROOT / ".env"
    secret = os.environ.get("SEARXNG_SECRET") or dotenv_values(env_path).get("SEARXNG_SECRET")
    if not secret:
        secret = token_urlsafe(48)
        set_key(str(env_path), "SEARXNG_SECRET", secret)
    env = {**os.environ, "SEARXNG_SECRET": secret, "SEARXNG_SETTINGS_PATH": str(Path(__file__).with_name("settings.yml"))}
    subprocess.run([str(PYTHON), "-m", "waitress", "--listen=127.0.0.1:8080", "searx.webapp:app"],
                   cwd=SOURCE, env=env, check=True)


if __name__ == "__main__":
    main()

