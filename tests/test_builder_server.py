import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "modular_builder"))

from builder_server import make_server  # noqa: E402


@pytest.fixture
def base(tmp_path):
    b = tmp_path / "base"
    (b / "packs" / "outfit").mkdir(parents=True)
    (b / "packs" / "outfit" / "nova.csv").write_text("prompt_piece\nred coat\nblue coat\n", encoding="utf-8")
    (b / "categories").mkdir()
    (b / "categories" / "x.csv").write_bytes(b"prompt_piece\nlegacy\n")
    return b


@pytest.fixture
def server(base):
    srv = make_server(base, 0)
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def _url(server, path):
    return f"http://127.0.0.1:{server.server_address[1]}{path}"


def _call(server, method, path, body=None, headers=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(_url(server, path), data=data, method=method, headers=headers or {})
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if resp.headers.get_content_type() == "application/json" else raw)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, raw


def test_binds_loopback(server):
    assert server.server_address[0] == "127.0.0.1"


def test_api_packs_lists_fixture(server):
    status, body = _call(server, "GET", "/api/packs")
    assert status == 200
    assert body["packs"] == [{
        "slot": "outfit", "theme": "nova", "variant": "", "tags": [], "path": "packs/outfit/nova.csv",
        "count": 2, "pieces": ["red coat", "blue coat"],
    }]


def test_api_packs_empty_without_packs_dir(tmp_path):
    srv = make_server(tmp_path, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert _call(srv, "GET", "/api/packs") == (200, {"packs": []})
    finally:
        srv.shutdown()
        srv.server_close()


def test_static_file_still_served(server):
    status, body = _call(server, "GET", "/categories/x.csv")
    assert status == 200 and body == b"prompt_piece\nlegacy\n"


def test_directory_listing_still_served(server):
    status, body = _call(server, "GET", "/categories/")
    assert status == 200 and b"x.csv" in body


def test_save_batch_overwrite(server, tmp_path):
    out = tmp_path / "out.txt"
    out.write_text("old\n", encoding="utf-8")
    status, body = _call(server, "POST", "/api/save-batch",
                         {"path": str(out), "mode": "overwrite", "lines": ["a", "b\r\n", "  "]})
    assert status == 200 and body == {"written": 2, "path": str(out)}
    assert out.read_bytes() == b"a\nb\n"


def test_save_batch_append_no_trailing_newline(server, tmp_path):
    out = tmp_path / "out.txt"
    out.write_bytes(b"old")
    _call(server, "POST", "/api/save-batch", {"path": str(out), "mode": "append", "lines": ["a"]})
    assert out.read_bytes() == b"old\na\n"


def test_save_batch_append_creates_file(server, tmp_path):
    out = tmp_path / "new.txt"
    _call(server, "POST", "/api/save-batch", {"path": str(out), "mode": "append", "lines": ["a"]})
    assert out.read_bytes() == b"a\n"


def test_save_batch_path_with_spaces(server, tmp_path):
    folder = tmp_path / "my prompts ü"
    folder.mkdir()
    out = folder / "Nova Batch.TXT"
    status, _ = _call(server, "POST", "/api/save-batch", {"path": str(out), "mode": "overwrite", "lines": ["é"]})
    assert status == 200 and out.read_text(encoding="utf-8") == "é\n"


@pytest.mark.parametrize("bad", ["relative.txt", "C:/x/out.csv", "C:/no/such/dir/out.txt"])
def test_save_batch_rejects_bad_paths(server, bad):
    status, body = _call(server, "POST", "/api/save-batch", {"path": bad, "mode": "overwrite", "lines": ["a"]})
    assert status == 400 and body["error"]


@pytest.mark.parametrize("payload", [
    {"mode": "sideways", "lines": ["a"]},
    {"mode": "overwrite", "lines": "a"},
    {"mode": "overwrite", "lines": [1]},
])
def test_save_batch_rejects_bad_payload(server, tmp_path, payload):
    payload = {"path": str(tmp_path / "o.txt"), **payload}
    status, body = _call(server, "POST", "/api/save-batch", payload)
    assert status == 400 and body["error"]
    assert not (tmp_path / "o.txt").exists()


def test_save_batch_rejects_foreign_origin(server, tmp_path):
    out = tmp_path / "out.txt"
    status, _ = _call(server, "POST", "/api/save-batch", {"path": str(out), "mode": "overwrite", "lines": ["a"]},
                      headers={"Origin": "http://evil.example"})
    assert status == 403 and not out.exists()


def test_save_batch_accepts_own_origin(server, tmp_path):
    out = tmp_path / "out.txt"
    origin = f"http://localhost:{server.server_address[1]}"
    status, _ = _call(server, "POST", "/api/save-batch", {"path": str(out), "mode": "overwrite", "lines": ["a"]},
                      headers={"Origin": origin})
    assert status == 200 and out.exists()


def test_recipe_roundtrip(server, base):
    recipe = {"name": "Nova pin-up", "slots": []}
    assert _call(server, "PUT", "/api/recipes/Nova%20pin-up", recipe) == (200, {"saved": "Nova pin-up"})
    assert _call(server, "PUT", "/api/recipes/_last", recipe)[0] == 200
    assert _call(server, "GET", "/api/recipes") == (200, {"recipes": ["Nova pin-up"]})
    assert _call(server, "GET", "/api/recipes/Nova%20pin-up") == (200, recipe)
    assert (base / "recipes" / "Nova pin-up.json").exists()
    assert _call(server, "DELETE", "/api/recipes/Nova%20pin-up") == (200, {"deleted": "Nova pin-up"})
    assert _call(server, "GET", "/api/recipes/Nova%20pin-up")[0] == 404
    assert _call(server, "DELETE", "/api/recipes/Nova%20pin-up")[0] == 404


def test_recipe_put_rejects_non_json(server):
    req = urllib.request.Request(_url(server, "/api/recipes/x"), data=b"not json", method="PUT")
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req)
    assert exc.value.code == 400


@pytest.mark.parametrize("name", ["..%2Fx", "a/b", "x" * 65, "a.b"])
def test_recipe_bad_names(server, base, name):
    status, _ = _call(server, "PUT", f"/api/recipes/{name}", {"name": "x"})
    assert status == 400
    assert not [p for p in base.parent.rglob("*.json")]


# --- final review fixes ---------------------------------------------------------------------------

def test_save_batch_with_no_lines_refuses_and_keeps_file(server, tmp_path):
    out = tmp_path / "out.txt"
    out.write_text("old1\nold2\n", encoding="utf-8")
    status, body = _call(server, "POST", "/api/save-batch",
                         {"path": str(out), "mode": "overwrite", "lines": ["", "  ", ""]})
    assert status == 400 and "nothing to write" in body["error"]
    assert out.read_text(encoding="utf-8") == "old1\nold2\n"


def test_save_batch_os_error_returns_json_500(server, tmp_path):
    folder = tmp_path / "looks_like.txt"
    folder.mkdir()
    status, body = _call(server, "POST", "/api/save-batch",
                         {"path": str(folder), "mode": "overwrite", "lines": ["a"]})
    assert status == 500 and "error" in body


def test_corrupt_recipe_returns_json_500(server, base):
    (base / "recipes").mkdir()
    (base / "recipes" / "bad.json").write_text("{not json", encoding="utf-8")
    status, body = _call(server, "GET", "/api/recipes/bad")
    assert status == 500 and "bad" in body["error"]


def test_recipe_put_leaves_no_temp_files(server, base):
    assert _call(server, "PUT", "/api/recipes/_last", {"name": "x"})[0] == 200
    assert sorted(p.name for p in (base / "recipes").iterdir()) == ["_last.json"]
