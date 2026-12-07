import json
import os
import subprocess
import sys
from pathlib import Path

SORTER = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "sorter"))


def run_app(script: str, tmp_path: Path) -> str:
    """Run `script` against a fresh SorterGUI in its own process (one Tk root per
    process); every settings/index path points into tmp_path, and nothing can
    download or touch the GPU."""
    prelude = f"""
import gui
from pathlib import Path
gui.DUP_SETTINGS_PATH = Path(r"{tmp_path / 'dup_settings.json'}")
gui.DUP_INDEX_PATH = Path(r"{tmp_path / 'idx.db'}")
gui.DATASET_SETTINGS_PATH = Path(r"{tmp_path / 'ds_settings.json'}")
shown = []
asked = []
answers = []
gui.messagebox.showerror = lambda *a, **k: shown.append(a)
gui.messagebox.showinfo = lambda *a, **k: shown.append(a)
def _ask(*a, **k):
    asked.append(a)
    return answers.pop(0) if answers else True
gui.messagebox.askyesno = _ask
gui.wd_present = lambda: True
gui.wd_download_size = lambda: 1_500_000_000
def _no_download(*a, **k): raise AssertionError("download attempted")
gui.download_wd = _no_download
gui.free_vram_gb = lambda: 12.0
"""
    done = subprocess.run([sys.executable, "-c", prelude + script], cwd=SORTER,
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"}, capture_output=True, text=True, encoding="utf-8", timeout=180)
    assert "OK" in done.stdout, done.stderr[-3000:]
    return done.stdout


def make_pics(tmp_path: Path, names=("a.png", "b.png")) -> Path:
    import numpy as np
    from PIL import Image
    folder = tmp_path / "pics"
    folder.mkdir()
    for i, name in enumerate(names):
        # distinct noise per image: flat colours would hash alike and count as look-alikes
        noise = np.random.default_rng(i).integers(0, 256, (64, 64, 3), dtype=np.uint8)
        Image.fromarray(noise).save(folder / name)
    return folder


# Run the build, then pump Tk until the window shows up (or `wait_for` says stop)
PUMP = """
import time
def pump(seconds=30, until=lambda: False):
    # worker threads call app.after(), which needs Tk to be inside mainloop()
    end = time.time() + seconds
    def tick():
        if until() or time.time() > end:
            app.quit()
        else:
            app.after(50, tick)
    app.after(50, tick)
    app.mainloop()
def opened():
    return [w for w in app.winfo_children() if type(w).__name__ == "DatasetWindow"]
"""


def test_dataset_mode_listed_and_form_built(tmp_path):
    run_app("""
app = gui.SorterGUI(); app.withdraw()
assert "Dataset Builder" in app.mode_menu.cget("values")
app.mode_var.set("Dataset Builder"); app._switch_mode(); app.update()
assert app.dataset_frame.winfo_manager() == "pack"
assert app.dataset_name_entry.winfo_exists()
# the WD threshold box only shows for the WD tagger
assert not app.dataset_threshold_row.winfo_manager()
app.dataset_tagger_var.set("WD tagger (better tags)"); app._dataset_tagger_changed(); app.update()
assert app.dataset_threshold_row.winfo_manager() == "pack"
app.destroy(); print("OK")
""", tmp_path)


def test_settings_roundtrip_and_bad_json(tmp_path):
    folder = tmp_path / "pics"
    folder.mkdir()
    run_app(f"""
app = gui.SorterGUI(); app.withdraw()
app.dataset_folders.append(r"{folder}")
app.dataset_root_entry.insert(0, r"{tmp_path / 'out'}")
app.dataset_name_entry.insert(0, "mychar")
app.dataset_trigger_entry.insert(0, "zxc")
app.dataset_format_var.set("Tags")
app.dataset_tagger_var.set("WD tagger (better tags)")
app.dataset_threshold_entry.delete(0, "end"); app.dataset_threshold_entry.insert(0, "0.5")
app.dataset_promptgen_entry.delete(0, "end"); app.dataset_promptgen_entry.insert(0, r"{tmp_path}")
app._dataset_save_settings()
app.destroy(); print("OK")
""", tmp_path)
    saved = json.loads((tmp_path / "ds_settings.json").read_text(encoding="utf-8"))
    assert saved == {"folders": [str(folder)], "output_root": str(tmp_path / "out"),
                     "name": "mychar", "trigger": "zxc", "caption_format": "tags",
                     "tagger": "wd", "wd_threshold": 0.5, "promptgen_dir": str(tmp_path)}
    run_app(f"""
app = gui.SorterGUI(); app.withdraw()
assert app.dataset_folders == [r"{folder}"]
s = app._dataset_settings()
assert (s.name, s.trigger, s.caption_format, s.tagger, s.wd_threshold) == \\
    ("mychar", "zxc", "tags", "wd", 0.5), s
assert s.output_root == r"{tmp_path / 'out'}" and s.promptgen_dir == r"{tmp_path}"
app.destroy(); print("OK")
""", tmp_path)
    (tmp_path / "ds_settings.json").write_text("{not json", encoding="utf-8")
    run_app("""
app = gui.SorterGUI(); app.withdraw()
s = app._dataset_settings()
assert (s.name, s.tagger, s.caption_format, s.wd_threshold) == ("", "promptgen", "tags+sentence", 0.35), s
assert app.dataset_folders == []
app.destroy(); print("OK")
""", tmp_path)


def test_build_rejects_bad_name_before_creating_anything(tmp_path):
    folder = make_pics(tmp_path)
    run_app(PUMP + f"""
tmp_path = Path(r"{tmp_path}")
app = gui.SorterGUI(); app.withdraw()
app.dataset_folders.append(r"{folder}")
app.dataset_root_entry.insert(0, r"{tmp_path / 'out'}")
(tmp_path / 'out').mkdir()
app.dataset_name_entry.insert(0, "a:b")
app._dataset_build()
assert shown and "name" in shown[0][1].lower(), shown
assert not opened()
assert list((tmp_path / 'out').iterdir()) == []
app.destroy(); print("OK")
""", tmp_path)


def test_build_checks_root_folders_and_promptgen_dir(tmp_path):
    folder = make_pics(tmp_path)
    run_app(f"""
app = gui.SorterGUI(); app.withdraw()
app.dataset_name_entry.insert(0, "x")
app._dataset_build()                       # no folders
assert shown and "folder" in shown[-1][1].lower(), shown
app.dataset_folders.append(r"{folder}")
app._dataset_build()                       # no output root
assert "output" in shown[-1][1].lower(), shown
app.dataset_root_entry.insert(0, r"{tmp_path / 'out'}")
app._dataset_build()                       # output root doesn't exist
assert "output" in shown[-1][1].lower(), shown
(Path(r"{tmp_path}") / 'out').mkdir()
app.dataset_promptgen_entry.delete(0, "end"); app.dataset_promptgen_entry.insert(0, r"{tmp_path / 'nope'}")
app._dataset_build()
assert "promptgen" in shown[-1][1].lower(), shown
assert len(shown) == 4
app.destroy(); print("OK")
""", tmp_path)


def _build_script(tmp_path, folder, extra_setup="", extra_asserts="", until="opened() or shown",
                  out=None):
    out = out or tmp_path / "out"
    return PUMP + f"""
made = []
def fake_factory(settings):
    made.append(settings); raise RuntimeError("not used")
app = gui.SorterGUI(); app.withdraw()
app._dataset_factory = fake_factory
app.dataset_folders.append(r"{folder}")
app.dataset_root_entry.insert(0, r"{out}")
Path(r"{out}").mkdir(exist_ok=True)
app.dataset_name_entry.insert(0, "mychar")
app.dataset_promptgen_entry.delete(0, "end"); app.dataset_promptgen_entry.insert(0, r"{tmp_path}")
{extra_setup}
app._dataset_build()
pump(until=lambda: {until})
{extra_asserts}
app.destroy(); print("OK")
"""


def test_build_opens_window_with_items(tmp_path):
    folder = make_pics(tmp_path)
    run_app(_build_script(tmp_path, folder, extra_asserts="""
assert not shown, shown
win = opened()[0]
assert len(win.items) == 2 and all(i.ticked for i in win.items)
assert win.captioner_factory is fake_factory
assert win.settings.name == "mychar" and win.settings.tagger == "promptgen"
assert (Path(win.settings.output_root) / "mychar" / "style_rules.txt").is_file()
win.destroy()
"""), tmp_path)


def test_build_restores_saved_manifest(tmp_path):
    folder = make_pics(tmp_path)
    ds = tmp_path / "out" / "mychar"
    ds.mkdir(parents=True)
    src = str(folder / "a.png")
    (ds / "dataset.json").write_text(json.dumps(
        {"items": [{"source": src, "ticked": False}]}), encoding="utf-8")
    run_app(_build_script(tmp_path, folder, extra_asserts="""
win = opened()[0]
by_name = {Path(i.source).name: i for i in win.items}
assert by_name["a.png"].ticked is False and by_name["b.png"].ticked is True
win.destroy()
"""), tmp_path)


def test_dataset_folder_inside_the_source_folder_is_not_a_source(tmp_path):
    import shutil
    folder = make_pics(tmp_path)
    out = folder / "out"
    ds = out / "mychar"
    ds.mkdir(parents=True)
    shutil.copyfile(folder / "a.png", ds / "0001.png")     # an earlier write: exact copies
    shutil.copyfile(folder / "b.png", ds / "0002.png")
    (ds / "0003.png").write_bytes(b"not a picture")       # and an unreadable one
    run_app(_build_script(tmp_path, folder, out=out, extra_asserts=f"""
assert not shown, shown
win = opened()[0]
names = sorted(Path(i.source).name for i in win.items)
assert names == ["a.png", "b.png"], [i.source for i in win.items]
assert all(i.ticked and i.dup_of is None for i in win.items)
win.destroy()
"""), tmp_path)


def test_declining_wd_download_opens_with_promptgen_for_this_run_only(tmp_path):
    folder = make_pics(tmp_path)
    run_app(_build_script(tmp_path, folder, extra_setup="""
gui.wd_present = lambda: False
import threading
size_threads = []
def fake_size():
    size_threads.append(threading.current_thread() is not threading.main_thread()); return 1_500_000_000
gui.wd_download_size = fake_size
answers.append(False)                      # "Download the WD tagger?" -> No
app.dataset_tagger_var.set("WD tagger (better tags)")
""", extra_asserts="""
assert size_threads == [True], size_threads      # the network lookup is off the Tk thread
assert "1.5 GB" in asked[0][1] and "Download the WD tagger" in asked[0][1], asked
win = opened()[0]
assert win.settings.tagger == "promptgen"
assert app._dataset_settings().tagger == "wd"          # the saved choice is untouched
win.destroy()
"""), tmp_path)


def test_accepting_wd_download_runs_on_a_worker_thread(tmp_path):
    folder = make_pics(tmp_path)
    run_app(_build_script(tmp_path, folder, extra_setup="""
import threading
present = []
gui.wd_present = lambda: bool(present)
calls = []
def fake_download(*a, **k):
    calls.append(threading.current_thread() is not threading.main_thread()); present.append(1)
gui.download_wd = fake_download
app.dataset_tagger_var.set("WD tagger (better tags)")
""", extra_asserts="""
assert calls == [True], calls
win = opened()[0]
assert win.settings.tagger == "wd"
win.destroy()
"""), tmp_path)


def test_failed_wd_download_shows_error_and_falls_back(tmp_path):
    folder = make_pics(tmp_path)
    run_app(_build_script(tmp_path, folder, extra_setup="""
gui.wd_present = lambda: False
def bad_download(*a, **k): raise OSError("no network")
gui.download_wd = bad_download
app.dataset_tagger_var.set("WD tagger (better tags)")
""", extra_asserts="""
pump(until=lambda: opened())
assert any("no network" in str(s) for s in shown), shown
win = opened()[0]
assert win.settings.tagger == "promptgen"
win.destroy()
"""), tmp_path)


def test_low_vram_and_no_gpu_ask_before_continuing(tmp_path):
    folder = make_pics(tmp_path)
    run_app(_build_script(tmp_path, folder, extra_setup="""
gui.free_vram_gb = lambda: 1.2
answers.append(False)
""", extra_asserts="""
assert "Only 1.2 GB of graphics memory is free (ComfyUI may be running). Continue anyway?" in asked[0][1], asked
pump(2)
assert not opened()
""", until="asked"), tmp_path)
    (tmp_path / "ds_settings.json").unlink()      # a fresh form, not the one the first run saved
    run_app(_build_script(tmp_path, folder, extra_setup="""
gui.free_vram_gb = lambda: None
answers.append(False)
""", extra_asserts="""
assert "No NVIDIA GPU found" in asked[0][1] and "CPU" in asked[0][1], asked
pump(2)
assert not opened()
""", until="asked"), tmp_path)
