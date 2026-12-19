"""Local server for the Modular Builder: static files plus a small JSON API.

Bound to 127.0.0.1 only.

    GET    /api/packs                 every packs/<slot>/*.csv with its pieces
    POST   /api/save-batch            {path, mode: overwrite|append, lines: [...]} -> writes a .txt
    GET    /api/recipes               {"recipes": [names]}  ("_last" is hidden)
    GET    /api/recipes/<name>        the recipe JSON
    PUT    /api/recipes/<name>        save the JSON body
    DELETE /api/recipes/<name>
"""
from __future__ import annotations

import json
import os
import re
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from packlib import list_packs

RECIPE_NAME_RE = re.compile(r"^[A-Za-z0-9 _-]{1,64}$")
LAST = "_last"


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _clean_lines(lines) -> list[str]:
    if not isinstance(lines, list) or not all(isinstance(x, str) for x in lines):
        raise ApiError(400, "lines must be a list of strings")
    out = []
    for line in lines:
        line = line.replace("\r", " ").replace("\n", " ").strip()
        if line:
            out.append(line)
    return out


def save_batch(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ApiError(400, "expected a JSON object")
    raw_path = payload.get("path")
    mode = payload.get("mode")
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ApiError(400, "path is required")
    path = Path(raw_path.strip())
    if not path.is_absolute():
        raise ApiError(400, f"path must be absolute (e.g. D:\\ComfyUI\\input\\prompts.txt): {raw_path}")
    if path.suffix.lower() != ".txt":
        raise ApiError(400, f"path must end in .txt: {raw_path}")
    if not path.parent.is_dir():
        raise ApiError(400, f"folder does not exist: {path.parent}")
    if mode not in ("overwrite", "append"):
        raise ApiError(400, "mode must be 'overwrite' or 'append'")
    lines = _clean_lines(payload.get("lines"))
    if not lines:
        raise ApiError(400, "nothing to write: every slot is empty (check the filter and the packs)")
    text = "".join(f"{line}\n" for line in lines)
    if mode == "append" and path.exists():
        existing = path.read_bytes()
        prefix = "\n" if existing and not existing.endswith(b"\n") else ""
        with path.open("ab") as f:
            f.write((prefix + text).encode("utf-8"))
    else:
        path.write_bytes(text.encode("utf-8"))
    return {"written": len(lines), "path": str(path)}


class BuilderHandler(SimpleHTTPRequestHandler):
    base_dir: Path = Path(".")

    def log_request(self, code="-", size="-"):  # quiet: only failed requests
        if str(int(code) if str(code).isdigit() else code).startswith(("4", "5")):
            super().log_request(code, size)

    # --- helpers -----------------------------------------------------------------------------
    def _send_json(self, status: int, body) -> None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ApiError(400, "body must be JSON")

    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        port = self.server.server_address[1]
        return origin in (f"http://127.0.0.1:{port}", f"http://localhost:{port}")

    def _recipe_path(self, raw_name: str) -> Path:
        name = unquote(raw_name)
        if not RECIPE_NAME_RE.match(name):
            raise ApiError(400, "recipe names may use letters, digits, space, - and _ (max 64)")
        return self.base_dir / "recipes" / f"{name}.json"

    def _api(self, method: str) -> bool:
        path = urlsplit(self.path).path
        if not path.startswith("/api/"):
            return False
        try:
            if method != "GET" and not self._origin_ok():
                raise ApiError(403, "requests from other sites are refused")
            if path == "/api/packs" and method == "GET":
                self._send_json(200, {"packs": list_packs(self.base_dir / "packs")})
            elif path == "/api/save-batch" and method == "POST":
                self._send_json(200, save_batch(self._read_json()))
            elif path == "/api/recipes" and method == "GET":
                folder = self.base_dir / "recipes"
                names = sorted(p.stem for p in folder.glob("*.json") if p.stem != LAST) if folder.is_dir() else []
                self._send_json(200, {"recipes": names})
            elif path.startswith("/api/recipes/"):
                self._recipe(method, path[len("/api/recipes/"):])
            else:
                raise ApiError(404, "unknown API route")
        except ApiError as e:
            self._send_json(e.status, {"error": str(e)})
        except OSError as e:
            self._send_json(500, {"error": f"could not read or write the file: {e}"})
        except ValueError as e:
            self._send_json(400, {"error": f"bad request: {e}"})
        return True

    def _recipe(self, method: str, raw_name: str) -> None:
        target = self._recipe_path(raw_name)
        name = target.stem
        if method == "GET":
            if not target.is_file():
                raise ApiError(404, f"no recipe named {name}")
            try:
                data = json.loads(target.read_text(encoding="utf-8"))
            except ValueError:
                raise ApiError(500, f"recipe {name} is damaged (not valid JSON): {target}")
            self._send_json(200, data)
        elif method == "PUT":
            body = self._read_json()
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, target)
            self._send_json(200, {"saved": name})
        elif method == "DELETE":
            if not target.is_file():
                raise ApiError(404, f"no recipe named {name}")
            target.unlink()
            self._send_json(200, {"deleted": name})
        else:
            raise ApiError(405, "method not allowed")

    # --- verbs -------------------------------------------------------------------------------
    def do_GET(self):
        if not self._api("GET"):
            super().do_GET()

    def do_HEAD(self):
        super().do_HEAD()

    def do_POST(self):
        if not self._api("POST"):
            self._send_json(405, {"error": "method not allowed"})

    def do_PUT(self):
        if not self._api("PUT"):
            self._send_json(405, {"error": "method not allowed"})

    def do_DELETE(self):
        if not self._api("DELETE"):
            self._send_json(405, {"error": "method not allowed"})


def make_server(base_dir: Path, port: int = 0) -> ThreadingHTTPServer:
    base_dir = Path(base_dir).resolve()
    handler = type("Handler", (BuilderHandler,), {"base_dir": base_dir})
    return ThreadingHTTPServer(("127.0.0.1", port), partial(handler, directory=str(base_dir)))
