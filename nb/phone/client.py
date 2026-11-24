"""Phone capture settings and the Worker's HTTP API (stdlib urllib, no httpx)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

URL_VAR = "NB_CAPTURE_URL"
TOKEN_VAR = "NB_CAPTURE_TOKEN"


class PhoneError(Exception):
    """The Worker couldn't be reached or refused the request."""


@dataclass(frozen=True)
class PhoneItem:
    id: str
    created_at: str  # ISO 8601, UTC
    text: str
    kind: str | None = None  # "todo" | "note" | None (decided by the text)


def settings() -> tuple[str, str] | None:
    """(url, token) from the environment (`.nb/.env` is loaded with the config), or
    None when phone capture isn't set up."""
    url = os.environ.get(URL_VAR, "").strip().rstrip("/")
    token = os.environ.get(TOKEN_VAR, "").strip()
    return (url, token) if url and token else None


def setup_link(url: str, token: str) -> str:
    """The one-time link that stores the token on the phone (the hash never reaches
    the server)."""
    return f"{url}/#token={token}"


def env_file() -> Path:
    """Where `nb phone deploy` saves the settings: the configured env_file, else
    `notes_root/.nb/.env`."""
    from nb.config import get_config

    config = get_config()
    return config.env_file or config.notes_root / ".nb" / ".env"


def save_settings(values: dict[str, str], path: Path | None = None) -> Path:
    """Set KEY=value lines in the env file (replacing earlier ones) and in os.environ."""
    path = path or env_file()
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    remaining = dict(values)
    out = []
    for line in lines:
        key = line.split("=", 1)[0].strip()
        if key in remaining:
            out.append(f"{key}={remaining.pop(key)}")
        else:
            out.append(line)
    out.extend(f"{k}={v}" for k, v in remaining.items())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    os.environ.update(values)
    return path


class PhoneClient:
    """The Worker's /items API."""

    def __init__(self, url: str, token: str, timeout: float = 10.0) -> None:
        self.url = url.rstrip("/")
        self.token = token
        self.timeout = timeout

    @classmethod
    def from_env(cls, timeout: float = 10.0) -> PhoneClient | None:
        from nb.config import get_config

        get_config()  # loads the .env files, if nothing has yet (the tray app)
        found = settings()
        return cls(*found, timeout=timeout) if found else None

    def _request(self, method: str, path: str, body: Any = None) -> Any:
        import urllib.error  # here, not at the top: maybe_pull's throttle check is free
        import urllib.request

        from nb import __version__

        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(f"{self.url}{path}", data=data, method=method)
        req.add_header("Authorization", f"Bearer {self.token}")
        req.add_header("User-Agent", f"nb-cli/{__version__}")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8") or "null")
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise PhoneError(
                    f"The Worker refused the token ({TOKEN_VAR}); run `nb phone deploy` again"
                ) from None
            raise PhoneError(f"The Worker answered HTTP {e.code}") from None
        except (urllib.error.URLError, OSError, ValueError) as e:
            reason = getattr(e, "reason", e)
            raise PhoneError(f"Couldn't reach {self.url}: {reason}") from None

    def pending(self) -> list[PhoneItem]:
        data = self._request("GET", "/items?pending=1") or {}
        return [
            PhoneItem(
                id=str(i["id"]),
                created_at=str(i.get("created_at") or ""),
                text=str(i.get("text") or ""),
                kind=i.get("kind"),
            )
            for i in data.get("items", [])
        ]

    def ack(self, ids: list[str]) -> None:
        if ids:
            self._request("POST", "/items/ack", {"ids": ids})

    def add(self, text: str, kind: str | None = None) -> str:
        """Post an item, as the form does (for smoke tests)."""
        data = self._request("POST", "/items", {"text": text, "kind": kind})
        return str(data["id"])
