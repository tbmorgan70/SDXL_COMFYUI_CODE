import os
import subprocess
import sys
from pathlib import Path

SORTER = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "sorter"))
UTF8_ENV = {**os.environ, "PYTHONIOENCODING": "utf-8"}


def run_app(script: str, tmp_path: Path) -> str:
    """Run `script` against a fresh SorterGUI in its own process."""
    prelude = f"""
import gui
from pathlib import Path
gui.DUP_SETTINGS_PATH = Path(r"{tmp_path / 'settings.json'}")
gui.DUP_INDEX_PATH = Path(r"{tmp_path / 'idx.db'}")
"""
    done = subprocess.run([sys.executable, "-c", prelude + script], cwd=SORTER,
                          capture_output=True, text=True, encoding="utf-8", timeout=120,
                          env=UTF8_ENV)
    assert "OK" in done.stdout, done.stderr[-3000:]
    return done.stdout


def test_people_mode_checkbox_defaults_off_and_reaches_the_sorter(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    from PIL import Image
    Image.new("RGB", (8, 8)).save(src / "a.png")
    run_app(f"""
app = gui.SorterGUI(); app.withdraw()
assert app.color_people_var.get() is False

calls = []
class FakeSorter:
    def __init__(self, logger): pass
    def sort_by_color(self, **kw):
        calls.append(kw); return True
class FakeProgress:
    def __init__(self, *a, **k): pass
    def enqueue(self, msg): pass
class SyncThread:
    def __init__(self, target, daemon=None): self.target = target
    def start(self): self.target()

gui.ColorSorter = FakeSorter
gui.ProgressWindow = FakeProgress
gui.Thread = SyncThread
asked = []
gui.messagebox.askyesno = lambda title, msg: asked.append(msg) or True

app.source_dir = r"{src}"
app.output_dir = r"{tmp_path / 'out'}"
app.color_people_var.set(True)
app.sort_by_color()
assert calls and calls[0]["people_mode"] is True, calls
assert "People mode: ON" in asked[0], asked
app.destroy(); print("OK")
""", tmp_path)
