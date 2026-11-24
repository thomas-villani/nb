"""`nb phone deploy`: create the D1 database and deploy the Worker with wrangler.

The Worker's source ships in the package (`nb/phone/worker/src`); the wrangler config
that points at it (with this account's database id) is generated into
`notes_root/.nb/phone/`, so nothing in the package or the notes changes. wrangler runs
through `npx` (no node_modules anywhere) and keeps its own login (`npx wrangler login`).

The token is a Worker secret, uploaded with the deploy (`--secrets-file`, a file that
exists only during the call), and saved with the URL in the env file `nb` loads.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from nb.phone.client import TOKEN_VAR, URL_VAR, save_settings

WORKER_NAME = "nb-capture"
DATABASE_NAME = "nb-capture"
WRANGLER = "wrangler@4"
COMPATIBILITY_DATE = "2026-11-01"
WORKER_MAIN = Path(__file__).parent / "worker" / "src" / "index.js"

_WORKERS_DEV_URL = re.compile(r"https://[\w.-]+\.workers\.dev")


class DeployError(Exception):
    pass


Runner = Callable[[list[str], Path, bool], tuple[int, str]]


def _run(args: list[str], cwd: Path, echo: bool) -> tuple[int, str]:
    """Run wrangler ARGS in CWD; returns (exit code, output). ECHO streams the output
    and leaves stdin attached, for prompts (e.g. choosing a workers.dev subdomain)."""
    npx = shutil.which("npx")
    if npx is None:
        raise DeployError("npx not found: install Node.js (https://nodejs.org) first")
    env = {**os.environ, "FORCE_COLOR": "0", "WRANGLER_SEND_METRICS": "false"}
    cmd = [npx, "--yes", WRANGLER, *args]
    if not echo:
        p = subprocess.run(
            cmd,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    proc = subprocess.Popen(
        cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    assert proc.stdout is not None
    chunks = []
    while True:
        chunk = proc.stdout.read1(4096)  # type: ignore[attr-defined]
        if not chunk:
            break
        text = chunk.decode("utf-8", errors="replace")
        chunks.append(text)
        sys.stdout.write(text)
        sys.stdout.flush()
    return proc.wait(), "".join(chunks)


def _json_from(output: str) -> object:
    """The JSON value in wrangler's output (it may print a banner first)."""
    start = min((i for i in (output.find("["), output.find("{")) if i >= 0), default=-1)
    if start < 0:
        raise DeployError(f"Expected JSON from wrangler, got:\n{output.strip()}")
    return json.loads(output[start:])


def find_database(run: Runner, cwd: Path) -> str | None:
    code, out = run(["d1", "list", "--json"], cwd, False)
    if code != 0:
        raise DeployError(f"`wrangler d1 list` failed:\n{out.strip()}")
    found = _json_from(out)
    for db in found if isinstance(found, list) else []:
        if isinstance(db, dict) and db.get("name") == DATABASE_NAME:
            return str(db.get("uuid") or db.get("id"))
    return None


def wrangler_config(database_id: str) -> dict:
    return {
        "name": WORKER_NAME,
        "main": WORKER_MAIN.as_posix(),
        "compatibility_date": COMPATIBILITY_DATE,
        "workers_dev": True,
        "d1_databases": [
            {
                "binding": "DB",
                "database_name": DATABASE_NAME,
                "database_id": database_id,
            }
        ],
    }


def deploy(
    workdir: Path,
    new_token: bool = False,
    run: Runner = _run,
    say: Callable[[str], None] = print,
) -> tuple[str, str]:
    """Deploy (or update) the Worker; returns (url, token) and saves them."""
    workdir.mkdir(parents=True, exist_ok=True)

    code, out = run(["whoami"], workdir, False)
    if code != 0 or "not authenticated" in out.lower():
        raise DeployError(
            "wrangler isn't logged in to Cloudflare. Run `npx wrangler login` once "
            "(it opens a browser), then `nb phone deploy` again."
        )

    database_id = find_database(run, workdir)
    if database_id is None:
        say(f"Creating the D1 database {DATABASE_NAME}...")
        code, out = run(["d1", "create", DATABASE_NAME], workdir, False)
        if code != 0:
            raise DeployError(f"`wrangler d1 create` failed:\n{out.strip()}")
        database_id = find_database(run, workdir)
        if database_id is None:
            raise DeployError("Created the database, but wrangler doesn't list it")

    config_path = workdir / "wrangler.json"
    config_path.write_text(
        json.dumps(wrangler_config(database_id), indent=2) + "\n", encoding="utf-8"
    )

    token = os.environ.get(TOKEN_VAR, "").strip()
    if new_token or not token:
        token = secrets.token_urlsafe(32)

    secrets_path = workdir / "secrets.json"
    secrets_path.write_text(json.dumps({TOKEN_VAR: token}), encoding="utf-8")
    say("Deploying the Worker...")
    try:
        code, out = run(
            [
                "deploy",
                "--config",
                str(config_path),
                "--secrets-file",
                str(secrets_path),
            ],
            workdir,
            True,
        )
    finally:
        secrets_path.unlink(missing_ok=True)
    if code != 0:
        raise DeployError("`wrangler deploy` failed (output above)")

    m = _WORKERS_DEV_URL.search(out)
    url = m.group(0) if m else os.environ.get(URL_VAR, "").strip()
    if not url:
        raise DeployError(
            "Deployed, but couldn't find the Worker's URL in wrangler's output; set "
            f"{URL_VAR} in your .nb/.env to its https://...workers.dev address"
        )
    save_settings({URL_VAR: url, TOKEN_VAR: token})
    return url, token
