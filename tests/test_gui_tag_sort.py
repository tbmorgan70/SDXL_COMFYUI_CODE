import os
import subprocess
import sys
from pathlib import Path

SORTER = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "sorter"))


def run_app(script: str, tmp_path: Path, pictures: int = 3) -> str:
    """Run `script` against a fresh SorterGUI in its own process (one Tk root per process)
    over a folder of small pictures. Nothing can download, load a model or touch the GPU."""
    from PIL import Image
    pics = tmp_path / "pics"
    pics.mkdir(exist_ok=True)
    for i in range(pictures):
        Image.new("RGB", (40, 60), (i * 60, 0, 0)).save(pics / f"{i}.png")
    prelude = f"""
import time
import gui
from pathlib import Path
gui.DUP_SETTINGS_PATH = Path(r"{tmp_path / 'dup_settings.json'}")
gui.DUP_INDEX_PATH = Path(r"{tmp_path / 'idx.db'}")
gui.DATASET_SETTINGS_PATH = Path(r"{tmp_path / 'ds_settings.json'}")
pics, tmp = Path(r"{pics}"), Path(r"{tmp_path}")

shown, asked, answers, taggers = [], [], [], []
gui.messagebox.showerror = lambda *a, **k: shown.append(a[1])
gui.messagebox.showinfo = lambda *a, **k: shown.append(a[1])
def _ask(*a, **k):
    asked.append(a[1])
    return answers.pop(0) if answers else True
gui.messagebox.askyesno = _ask
gui.wd_present = lambda: True
gui.wd_download_size = lambda: 1_260_000_000
def _no_download(*a, **k): raise AssertionError("download attempted")
gui.download_wd = _no_download
gui.free_vram_gb = lambda: 6.0

class FakeTagger:
    on_gpu = True
    def __init__(self): self.calls = 0; taggers.append(self)
    def tags(self, img): self.calls += 1; return [("full body", 0.8)]
    def close(self): pass

def pump(until=lambda: False, seconds=30):
    # worker threads call app.after(), which needs Tk to be inside mainloop()
    end = time.time() + seconds
    def tick():
        app.quit() if until() or time.time() > end else app.after(50, tick)
    app.after(50, tick)
    app.mainloop()

def windows(kind): return [w for w in app.winfo_children() if type(w).__name__ == kind]
def previews(): return windows("TagPreviewWindow")
def log(): return app.status_text.get("1.0", "end")

def go(group="Framing", until=lambda: previews() or shown):
    app.mode_var.set("Sort by Tag"); app._switch_mode()
    app.source_dir = str(pics)
    app.tag_group_var.set(group)
    app.sort_by_tag()
    pump(until)

app = gui.SorterGUI(); app.withdraw()
app._tag_factory = FakeTagger
"""
    done = subprocess.run([sys.executable, "-c", prelude + script + '\napp.destroy(); print("OK")'],
                          cwd=SORTER, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                          capture_output=True, text=True, encoding="utf-8", timeout=100)
    assert "OK" in done.stdout, done.stderr[-3000:]
    return done.stdout


def test_mode_is_listed_after_color_and_shows_its_form(tmp_path):
    run_app("""
modes = app.mode_menu.cget("values")
assert modes[modes.index("Sort by Color") + 1] == "Sort by Tag"
app.source_dir = str(pics)
app.mode_var.set("Sort by Tag"); app._switch_mode(); app.update()
assert app.tag_frame.winfo_manager() == "pack"
assert app.tag_src_label.cget("text") == str(pics)      # the folder it will really use
assert app.tag_group_menu.cget("values") == ["Framing", "Pose", "Setting", "Hair Color", "Medium",
                                             "Shape", "Size"]
gui.filedialog.askdirectory = lambda **k: str(tmp)
app._choose_directory("source")
assert app.tag_src_label.cget("text") == str(tmp)
app.mode_var.set("Sort by Color"); app._switch_mode(); app.update()
assert app.tag_frame.winfo_manager() == ""
""", tmp_path)


def test_bad_folders_are_refused_before_scanning(tmp_path):
    run_app("""
app.mode_var.set("Sort by Tag"); app._switch_mode()
app.source_dir = None
app.run_operation()
assert "source" in shown[0].lower(), shown
app.source_dir = str(pics)
app.tag_out_entry.insert(0, str(pics).upper())          # the same folder, spelled differently
app.run_operation()
assert "output" in shown[1].lower(), shown
assert not gui.DUP_INDEX_PATH.exists()
""", tmp_path)


def test_framing_scans_tags_and_opens_the_preview(tmp_path):
    run_app("""
go()
win = previews()[0]
assert win.counts == [("Full Body", 3)], (win.counts, shown)
assert win.output == str(pics / "tag_sorted") and win.move is False
assert [t.calls for t in taggers] == [3]
assert "CPU" not in log()
assert not windows("ProgressWindow")
win.destroy()

# again, moving to a chosen folder: nothing left to tag, so no model and no questions
gui.wd_present = lambda: False
app.tag_out_entry.insert(0, str(tmp / "out")); app.tag_move_var.set(True)
go("Pose")
win = previews()[0]
assert win.counts == [("Unsure", 3)] and win.output == str(tmp / "out") and win.move is True
assert len(taggers) == 1 and not asked
""", tmp_path)


def test_shape_never_asks_for_or_loads_the_model(tmp_path):
    run_app("""
gui.wd_present = lambda: False
gui.free_vram_gb = lambda: 0.1
go("Shape")
assert previews()[0].counts == [("Portrait", 3)]
assert not taggers and not asked
""", tmp_path)


def test_declining_the_download_stops_without_a_preview(tmp_path):
    run_app("""
gui.wd_present = lambda: False
answers.append(False)
go(until=lambda: "not downloaded" in log())
assert "1.3 GB" in asked[0], asked
assert "not downloaded" in log() and not previews() and not taggers
""", tmp_path)


def test_download_then_tag_and_a_failed_download(tmp_path):
    run_app("""
gui.wd_present = lambda: False
def bad(*a, **k): raise OSError("no network")
gui.download_wd = bad
go()
assert "no network" in shown[0] and "PromptGen" not in shown[0] and not previews(), shown
shown.clear()
gui.download_wd = lambda *a, **k: None
go()
assert previews()[0].counts == [("Full Body", 3)]
""", tmp_path)


def test_stop_during_tagging_keeps_the_tags_and_opens_no_preview(tmp_path):
    run_app("""
class Slow(FakeTagger):
    def tags(self, img):
        if self.calls == 1:             # the user presses Cancel during the second picture
            app.after(0, windows("ProgressWindow")[0].on_cancel)
            time.sleep(0.5)
        return super().tags(img)
app._tag_factory = Slow
go(until=lambda: "Stopped" in log())
assert "2 of 3" in log(), log()
assert not previews()
app._tag_factory = FakeTagger
go()
assert taggers[-1].calls == 1 and previews()[0].counts == [("Full Body", 3)]
""", tmp_path)


def test_cpu_fallback_is_logged(tmp_path):
    run_app("""
class OnCpu(FakeTagger):
    on_gpu = False
app._tag_factory = OnCpu
go()
assert previews() and "running on the CPU" in log(), log()
""", tmp_path)


def test_low_graphics_memory_asks_first(tmp_path):
    run_app("""
gui.free_vram_gb = lambda: 1.2
answers.append(False)
go(until=lambda: asked)
pump(seconds=1)
assert "Only 1.2 GB" in asked[0] and not previews() and not taggers
""", tmp_path)


def test_model_load_failure_shows_the_error(tmp_path):
    run_app("""
def broken(): raise RuntimeError("bad model file")
app._tag_factory = broken
go()
assert "bad model file" in shown[0] and not previews() and not windows("ProgressWindow")
""", tmp_path)


def test_nothing_to_sort_says_so(tmp_path):
    run_app("""
go("Shape")
assert "No images" in shown[0] and not previews(), shown
""", tmp_path, pictures=0)


def test_unsure_opens_in_triage_with_the_sorted_folders_as_buckets(tmp_path):
    run_app("""
out = tmp / "out"
(out / "Unsure").mkdir(parents=True)
(pics / "0.png").rename(out / "Unsure" / "0.png")
app._tag_open_triage(str(out / "Unsure"), ["Full Body", "Close-up"])
win = windows("TriageWindow")[0]
assert win.sorter.buckets == ["Full Body", "Close-up", "Trash"]
assert win.sorter.dest_root == out and len(win.sorter.images) == 1
""", tmp_path)


def test_the_same_folder_through_a_junction_is_refused(tmp_path):
    run_app("""
import _winapi
_winapi.CreateJunction(str(pics), str(tmp / "link"))
app.mode_var.set("Sort by Tag"); app._switch_mode()
app.source_dir = str(tmp / "link")
app.tag_out_entry.insert(0, str(pics))
app.run_operation()
assert "output" in shown[0].lower(), shown
""", tmp_path)


def test_closing_sorter_finishes_the_current_file_first(tmp_path):
    run_app("""
import shutil
import core.file_operations as fo
real, state = shutil.copy2, []
def slow(src, dst, **k):
    state.append("started")
    time.sleep(1.5)
    real(src, dst)
    state.append("finished")
fo.shutil.copy2 = slow
go("Shape")
previews()[0].start(confirm=False)
pump(until=lambda: state)
destroyed = []
really = app.destroy
app.destroy = lambda: (destroyed.append(list(state)), app.quit())
app._on_app_close()
pump(until=lambda: destroyed)
app.destroy = really
assert destroyed == [["started", "finished"]], destroyed     # the current file, and no more
""", tmp_path)
