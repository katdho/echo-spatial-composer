"""previews.py: audio for the Preview buttons on the cards in step 1, rendered ahead of time

Every card on the setup screen has a Preview button:
  Option 1 (example scenes)   the finished scene, rendered the same way "Render and play" does
  Option 2 (instruments)      the instrument's pure sound, dry, with no silent parts

These are rendered once, before the page is served, and kept as WAV files in `previews/`
(next to app.py), so pressing Preview plays right away, with nothing rendering at that moment.
A file's name carries a fingerprint of the ECHO code and of the scene, so editing a preset,
a sound or the DSP renders that preview again, and nothing out of date is ever played.

  ensure_all()   render whatever is missing (the first run takes a while, later runs don't)
  get(id)        path of one preview, rendering it first if it is missing
  catalog_info() what the browser needs to show and fetch the previews

Run `python prerender.py` to do this step on its own (for example at deploy time).
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PREVIEW_DIR = Path(os.environ.get("ECHO_PREVIEW_DIR") or ROOT / "previews")
FS = 44100

_lock = threading.RLock()
_id_locks: dict[str, threading.Lock] = {}
_state: dict = {}


# ---------------------------------------------------------------------------- what gets previewed


def _code_fingerprint() -> str:
    """Hash of every .py file of ECHO and of the composition: changes whenever the audio could"""
    with _lock:
        if "code" not in _state:
            h = hashlib.sha1()
            files = sorted(HERE.glob("*.py")) + sorted(ROOT.glob("composition.py"))
            for f in files:
                h.update(f.name.encode())
                h.update(f.read_bytes())
            _state["code"] = h.hexdigest()
        return _state["code"]


def _sig(obj) -> str:
    return hashlib.sha1((_code_fingerprint() + json.dumps(obj, sort_keys=True, default=str)).encode()).hexdigest()[:10]


def entries() -> dict[str, dict]:
    """{preview id: {"type": "scene" | "sound", "label", "key", ...}} for every card with a Preview button.

    Ids are "scene_<preset id>" and "sound_<kind id>". Built fresh each call (cheap), so it
    follows the catalog."""
    from . import webui
    out: dict[str, dict] = {}
    for p in webui.PRESETS:
        state = webui.expand_preset(p)
        out["scene_" + p["id"]] = dict(type="scene", label=p["label"], state=state, key=_sig(state))
    for k in webui.KINDS:
        if not k.get("hidden"):
            out["sound_" + k["id"]] = dict(type="sound", label=k["label"], kind=k["id"], key=_sig(["sound", k["id"]]))
    return out


def _path(pid: str, entry: dict) -> Path:
    return PREVIEW_DIR / f"{pid}-{entry['key']}.wav"


# ---------------------------------------------------------------------------- writing audio


def write_wav16(path: Path, samples: np.ndarray, fs: int = FS) -> None:
    """Write float samples (n,) or (n, channels) as a 16-bit WAV, atomically"""
    y = np.asarray(samples, dtype=np.float64)
    if y.ndim == 1:
        y = y[:, None]
    pcm = (np.clip(y, -1.0, 1.0) * 32767.0).round().astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(pcm.shape[1])
        w.setsampwidth(2)
        w.setframerate(int(fs))
        w.writeframes(pcm.tobytes())
    os.replace(tmp, path)


def seconds_of(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def _render(pid: str, entry: dict) -> Path:
    from . import webui
    from .clips import loudness_normalize, pure_clip
    path = _path(pid, entry)
    if entry["type"] == "scene":
        samples, fs, _, _ = webui.render_samples(entry["state"], track_change=False)
        write_wav16(path, samples, fs)
    else:
        audio, _ = webui.make_audio(entry["kind"])
        mono = np.asarray(audio.as_mono().samples[:, 0], dtype=np.float64)
        # 10 s at most, and never silence at the ends or in the middle (a no-op for the inst_* clips)
        write_wav16(path, loudness_normalize(pure_clip(mono, audio.sample_rate)), audio.sample_rate)
    return path


# ---------------------------------------------------------------------------- public API


def get(pid: str) -> Path | None:
    """Path of preview `pid`, rendered now if it isn't on disk yet. None for an unknown id."""
    entry = entries().get(pid)
    if entry is None:
        return None
    path = _path(pid, entry)
    if path.is_file():
        return path
    with _lock:
        lock = _id_locks.setdefault(pid, threading.Lock())
    with lock:                                  # two requests for one preview render it once
        if not path.is_file():
            _render(pid, entry)
    return path


def _clean(current: dict[str, dict]) -> None:
    """Delete previews of scenes and sounds that no longer exist or have changed"""
    if not PREVIEW_DIR.is_dir():
        return
    keep = {_path(pid, e).name for pid, e in current.items()}
    for f in PREVIEW_DIR.glob("*.wav"):
        if f.name not in keep:
            f.unlink(missing_ok=True)
    for f in PREVIEW_DIR.glob("*.tmp"):
        f.unlink(missing_ok=True)


def ensure_all(progress=None, force: bool = False) -> int:
    """Render every missing preview (all of them with force=True). Returns how many were rendered.

    `progress(done, total, label)` is called before each one is rendered."""
    current = entries()
    _clean(current)
    todo = [(pid, e) for pid, e in current.items() if force or not _path(pid, e).is_file()]
    # quick ones first, so most of the cards are ready early; the full composition goes last
    todo.sort(key=lambda it: (it[1]["type"] == "scene", len(it[1].get("state", {}).get("sources", []))))
    for n, (pid, e) in enumerate(todo, 1):
        if progress:
            progress(n, len(todo), e["label"])
        with _lock:
            lock = _id_locks.setdefault(pid, threading.Lock())
        with lock:
            if force or not _path(pid, e).is_file():
                _render(pid, e)
    return len(todo)


def catalog_info() -> dict[str, dict]:
    """What the browser needs: {"scenes": {preset id: info}, "sounds": {kind id: info}}, where
    info is {"url", "seconds"?}. `seconds` is there once the preview has been rendered."""
    out = {"scenes": {}, "sounds": {}}
    for pid, e in entries().items():
        info = {"url": f"/api/preview/{pid}?v={e['key']}"}
        path = _path(pid, e)
        if path.is_file():
            try:
                info["seconds"] = round(seconds_of(path), 1)
            except Exception:
                pass
        if e["type"] == "sound":
            out["sounds"][e["kind"]] = info
        else:
            out["scenes"][pid[len("scene_"):]] = info
    return out


def run_cli(force: bool = False) -> None:
    """Render everything with progress on the terminal (used by prerender.py and at launch)"""
    t0 = time.time()
    total_box = [0]

    def show(n, total, label):
        total_box[0] = total
        print(f"  Preparing previews {n}/{total}: {label}", flush=True)

    made = ensure_all(show, force=force)
    if made:
        print(f"  {made} preview(s) ready in {time.time() - t0:.0f} s. "
              f"They are kept in {PREVIEW_DIR}, so this only happens once.\n", flush=True)
    else:
        print("  Previews are up to date.\n", flush=True)
