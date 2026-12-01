"""clips.py: cut a "pure" clip of one instrument out of a long part

A part of the composition is 75 s long, but the instrument only plays for some of it,
so the rest is silence. For the "Build your own" cards we want just the sound of the
instrument: no lead-in, no rests, no dead tail.

pure_clip() finds where the part is audible, joins the audible stretches (with a short
crossfade so there is no click) and returns a mono clip with no silent parts. Rests
shorter than `gap_s` are kept because they are part of the rhythm (spiccato strings and
percussion are full of them); anything longer is cut out.

Plain NumPy, no pyquist, so it can be tested on its own.
"""

from __future__ import annotations
import numpy as np

FS = 44100


def _envelope(x: np.ndarray, fs: int, hop_s: float = 0.01) -> tuple[np.ndarray, int]:
    """RMS level per `hop_s` block (one value per block), and the block length in samples"""
    hop = max(1, int(round(hop_s * fs)))
    n = len(x) // hop
    if n == 0:
        return np.zeros(0), hop
    blocks = x[:n * hop].reshape(n, hop)
    return np.sqrt(np.mean(blocks ** 2, axis=1)), hop


def audible_segments(x: np.ndarray, fs: int = FS, floor_db: float = -48.0,
                     gap_s: float = 0.35) -> list[tuple[int, int]]:
    """[(start, end), ...] in samples where the sound is audible.

    A block is audible when it is within `floor_db` of the part's loud level (its 98th
    percentile, so one crash cymbal does not set the bar). Silent runs shorter than
    `gap_s` do not split a segment."""
    env, hop = _envelope(x, fs)
    if len(env) == 0:
        return []
    loud = float(np.percentile(env, 98))
    if loud <= 1e-9:
        return []
    on = env > loud * 10.0 ** (floor_db / 20.0)

    idx = np.flatnonzero(on)
    if len(idx) == 0:
        return []
    max_gap = int(round(gap_s * fs / hop))
    # split wherever two audible blocks are more than max_gap blocks apart
    breaks = np.flatnonzero(np.diff(idx) > max_gap + 1)
    starts = np.r_[idx[0], idx[breaks + 1]]
    ends = np.r_[idx[breaks], idx[-1]] + 1
    pre = int(round(0.015 * fs))                     # keep the attack just before the first loud block
    return [(max(0, int(s) * hop - pre), min(len(x), int(e) * hop)) for s, e in zip(starts, ends)]


def _quietest_cut(x: np.ndarray, fs: int, lo: int, hi: int) -> int:
    """Sample index in [lo, hi) with the lowest short-term level: a gentler place to end a clip"""
    env, hop = _envelope(x[lo:hi], fs)
    if len(env) == 0:
        return hi
    return lo + int(np.argmin(env)) * hop + hop // 2


def pure_clip(x: np.ndarray, fs: int = FS, min_s: float = 4.0, max_s: float = 10.0,
              floor_db: float = -48.0, gap_s: float = 0.35, xfade_s: float = 0.03) -> np.ndarray:
    """A mono float32 clip of `x` with no silent parts, between `min_s` and `max_s` long
    (shorter only when the part itself has less sound than that).

    Uses the longest audible stretch. If that is shorter than `min_s`, the next longest
    stretches are joined on, in the order they occur in the part."""
    x = np.asarray(x, dtype=np.float64).reshape(-1)
    segs = audible_segments(x, fs, floor_db, gap_s)
    if not segs:
        raise ValueError("That part has no audible sound")

    take = []                                         # (start, end), chosen
    total = 0
    for s, e in sorted(segs, key=lambda se: se[0] - se[1]):      # longest first
        if total >= min_s * fs:
            break
        take.append((s, e))
        total += e - s
    take.sort()

    xf = int(round(xfade_s * fs))
    out = np.zeros(0)
    for s, e in take:
        seg = x[s:e].copy()
        if len(out) and len(seg) > 2 * xf and len(out) > 2 * xf:
            ramp = np.linspace(0.0, 1.0, xf)
            out[-xf:] = out[-xf:] * (1.0 - ramp) + seg[:xf] * ramp
            seg = seg[xf:]
        out = np.concatenate([out, seg])

    cap = int(max_s * fs)
    if len(out) > cap:
        out = out[:_quietest_cut(out, fs, cap - int(1.5 * fs), cap)]

    # tiny fades: the attack stays, only the edges lose any click
    fi, fo = int(0.004 * fs), int(0.04 * fs)
    out[:fi] *= np.linspace(0.0, 1.0, fi)
    out[-fo:] *= np.linspace(1.0, 0.0, fo)
    return out.astype(np.float32)


def silent_fraction(x: np.ndarray, fs: int = FS, floor_db: float = -48.0, longer_than_s: float = 0.35) -> float:
    """Share of `x` that sits in silent stretches longer than `longer_than_s` (0 for a pure clip).
    Measured against the clip's own loudness, as audible_segments does."""
    x = np.asarray(x, dtype=np.float64).reshape(-1)
    env, hop = _envelope(x, fs)
    if len(env) == 0:
        return 1.0
    off = env <= float(np.percentile(env, 98)) * 10.0 ** (floor_db / 20.0)
    run, lost = 0, 0
    for v in np.append(off, False):
        if v:
            run += 1
        else:
            if run * hop > longer_than_s * fs:
                lost += run
            run = 0
    return lost / len(env)


def loudness_normalize(x: np.ndarray, rms_dbfs: float = -20.0, peak_dbfs: float = -1.0) -> np.ndarray:
    """Scale to a common loudness (RMS), but never past `peak_dbfs`, so previews sit at similar volume"""
    x = np.asarray(x, dtype=np.float64)
    rms = float(np.sqrt(np.mean(x ** 2))) + 1e-12
    peak = float(np.abs(x).max()) + 1e-12
    g = min(10.0 ** (rms_dbfs / 20.0) / rms, 10.0 ** (peak_dbfs / 20.0) / peak)
    return (x * g).astype(np.float32)
