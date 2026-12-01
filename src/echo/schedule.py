"""schedule.py: the composition scheduler

One pyquist `pq.Score` holds everything that happens in a scene, in time order:

  musical events   {"track": id, "type": "play", "start": a, "end": b, "offset": o, "duration": b-a}
                   "this sound is audible from a to b, starting o seconds into the sound"
  spatial events   {"track": id, "type": "move", "motion": "Orbit"|"Spiral"|"Oscillate"|"Flyby"|"path", ...}
                   "this sound is moving like this from `time` for `duration` seconds"
                   (a "path" event is one position keyframe: duration 0, with x and y)

The engine renders the musical events (`Schedule.track_audio`, which calls `Score.render`), the
web panel draws both kinds (`Schedule.to_json`), and the two always agree because they read the
same Score.

A sound's clips are what the browser edits:
    clips = [{"start": 6, "end": 12, "offset": 0}, ...]          seconds
Cutting a clip in two gives the second half an `offset`, so the sound carries on where it was,
as a cut does in a sequencer. A sound with no `clips` at all plays from its Start Time to the end
of the scene, exactly as it did before the scheduler existed.

Position, Doppler, volume and reverb curves are functions of scene time, so they keep running
while a sound is silent: a sound that re-enters is wherever its path has taken it by then.
"""

from __future__ import annotations
import math
from typing import Iterable, Optional, Sequence
import numpy as np
import pyquist as pq

PLAY = "play"
MOVE = "move"
MAX_CLIPS = 64          # per sound, like the keyframe limit in webui
MIN_CLIP = 0.02         # seconds; anything shorter is dropped as noise
HEAD_FADE = 0.005       # fade-in (s) for a clip that starts partway into its sound, so a cut doesn't click
JOIN = 1e-3             # seconds: how close two clips must be to count as one continuous sound
CONTINUOUS = ("Orbit", "Spiral", "Oscillate")


def _finite(v, default=None):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) else default


def _row(raw):
    """A clip from the browser ({"start", "end", "offset"} or [start, end, offset]) as floats, or None"""
    if isinstance(raw, dict):
        a, b, o = raw.get("start"), raw.get("end"), raw.get("offset", 0)
    elif isinstance(raw, (list, tuple)) and len(raw) >= 2:
        a, b, o = raw[0], raw[1], (raw[2] if len(raw) > 2 else 0)
    else:
        return None
    a, b, o = _finite(a), _finite(b), _finite(o, 0.0)
    return None if a is None or b is None else (a, b, max(o, 0.0))


def first_start(settings: dict) -> float:
    """When a sound first enters: its earliest clip, or its Start Time if it has no clips.
    A fly-by is timed from this, so the pass begins when the sound does"""
    rows = settings.get("clips")
    if isinstance(rows, (list, tuple)):
        starts = [r[0] for r in map(_row, rows[:MAX_CLIPS]) if r is not None and r[1] - r[0] >= MIN_CLIP]
        if starts:
            return max(0.0, min(starts))
    return max(0.0, _finite(settings.get("start"), 0.0))


def clean_clips(raw, length: float, start: float = 0.0) -> list[tuple[float, float, float]]:
    """Clips for a scene `length` seconds long, as sorted, non-overlapping (start, end, offset) tuples.

    `raw` None (or not a list) is the old behaviour: from `start` to the end. An empty list is a
    sound that never plays. Bad rows are dropped, times are clamped into the scene, and clips that
    overlap are merged (two overlapping copies of one sound would just double it). So are clips
    that carry straight on from each other, such as the two halves of a fresh cut"""
    if not isinstance(raw, (list, tuple)):
        return [(start, length, 0.0)] if 0 <= start < length else []
    rows = []
    for r in map(_row, raw[:MAX_CLIPS]):
        if r is None:
            continue
        a, b, o = r
        a, b = min(max(a, 0.0), length), min(max(b, 0.0), length)
        if b - a >= MIN_CLIP:
            rows.append((a, b, o))
    rows.sort()
    out: list[tuple[float, float, float]] = []
    for a, b, o in rows:
        if out and a < out[-1][1]:
            pa, pb, po = out[-1]
            out[-1] = (pa, max(pb, b), po)
        elif out and abs(a - out[-1][1]) <= JOIN and abs(o - (out[-1][2] + out[-1][1] - out[-1][0])) <= 2 * JOIN:
            # a clip that carries straight on from the one before (what a cut makes) is one
            # continuous sound: rendering it as two would fade out and in at the join
            pa, pb, po = out[-1]
            out[-1] = (pa, b, po)
        else:
            out.append((a, b, o))
    return out


def spatial_events(motion: str, length: float, entrance: float, pass_time: float = 6.0,
                   path: Optional[Sequence] = None) -> list[tuple[float, dict]]:
    """How one sound moves, as (time, kwargs) events for the timeline.

    `path` is its cleaned keyframes [(t, x, y, ...), ...], which replace the movement pattern.
    A static sound has no spatial events"""
    if path:
        return [(float(row[0]), dict(motion="path", x=float(row[1]), y=float(row[2]), duration=0.0))
                for row in path]
    if motion in CONTINUOUS:
        return [(0.0, dict(motion=motion, duration=float(length)))]
    if motion == "Flyby":
        return [(float(entrance), dict(motion="Flyby", duration=float(pass_time)))]
    return []


class Schedule:
    """A scene's musical and spatial events in one pq.Score, with the questions the engine and
    the web panel ask of it"""

    def __init__(self, score: pq.Score, length: float):
        self.score = score
        self.length = float(length)

    @classmethod
    def build(cls, tracks: Iterable[dict], length: float) -> "Schedule":
        """`tracks`: dicts with `id`, `clips` [(start, end, offset), ...], optional `spatial`
        [(time, kwargs), ...] and optional `enabled` (default True)"""
        events = []
        for tr in tracks:
            base = dict(track=tr["id"], enabled=bool(tr.get("enabled", True)))
            for a, b, o in tr.get("clips", ()):
                events.append((a, dict(base, type=PLAY, start=a, end=b, offset=o, duration=b - a)))
            for t, kw in tr.get("spatial", ()):
                events.append((t, dict(base, type=MOVE, **kw)))
        events.sort(key=lambda e: e[0])          # stable: events at one time keep their track order
        return cls(pq.Score(events), length)

    # --- views of the Score ---------------------------------------------------------------
    def _of(self, kind: str, track=None) -> pq.Score:
        return pq.Score(e for e in self.score
                        if e.kwargs["type"] == kind and (track is None or e.kwargs["track"] == track))

    def plays(self, track=None) -> pq.Score:
        """The musical events, of one track or of all"""
        return self._of(PLAY, track)

    def moves(self, track=None) -> pq.Score:
        """The spatial events, of one track or of all"""
        return self._of(MOVE, track)

    def playing_at(self, t: float) -> list:
        """The tracks that are audible at time `t`, in the order they first enter"""
        out: list = []
        for e in self.plays():
            k = e.kwargs
            if k["enabled"] and k["start"] <= t < k["end"] and k["track"] not in out:
                out.append(k["track"])
        return out

    def together(self, min_tracks: int = 2) -> list[dict]:
        """The stretches where at least `min_tracks` sounds play at once:
        [{"start", "end", "tracks": [...]}], neighbouring stretches with the same sounds joined"""
        plays = [e.kwargs for e in self.plays() if e.kwargs["enabled"]]
        edges = sorted({k[x] for k in plays for x in ("start", "end")})
        out: list[dict] = []
        for a, b in zip(edges, edges[1:]):
            mid = (a + b) / 2
            tracks: list = []
            for k in plays:
                if k["start"] <= mid < k["end"] and k["track"] not in tracks:
                    tracks.append(k["track"])
            if len(tracks) < min_tracks:
                continue
            if out and out[-1]["end"] == a and out[-1]["tracks"] == tracks:
                out[-1]["end"] = b
            else:
                out.append(dict(start=a, end=b, tracks=tracks))
        return out

    # --- rendering ------------------------------------------------------------------------
    def track_audio(self, track, audio: np.ndarray, fs: int, n_total: int, n_dur: int,
                    loop: bool = True, fade: int = 0) -> np.ndarray:
        """One sound's audio laid along the scene: `n_total` samples, with the sound audible only
        during its clips. The clips are this track's play events, mixed by `Score.render`.

        Each clip starts the sound `offset` seconds in, loops (or plays once, if `loop` is False)
        until the clip ends, and fades out over `fade` samples. Nothing plays past `n_dur`
        samples, the length of the scene before the effect tail"""
        x = np.zeros(n_total)
        plays = self.plays(track)
        L = len(audio)
        if not len(plays) or not L:
            return x
        head = int(HEAD_FADE * fs)

        def instrument(start, end, offset, **_):
            a = int(start * fs)
            n = min(int(end * fs), n_dur) - a
            if n <= 0:
                return pq.Audio.zeros(1, 1, sample_rate=fs)
            off = int(round(offset * fs))
            if loop:
                seg = np.resize(np.roll(audio, -(off % L)) if off % L else audio, n)
            else:
                seg = np.pad(audio[off:off + n], (0, n))[:n]
            seg = seg.astype(np.float64)               # a copy, so the fades never touch the source
            f = min(fade, n)
            if f > 0:
                seg[-f:] *= np.linspace(1.0, 0.0, f)
            if off > 0 and head > 1:
                h = min(head, n // 2)
                seg[:h] *= np.linspace(0.0, 1.0, h)
            return pq.Audio(seg.astype(np.float32), fs)

        mixed = plays.render(instrument).samples[:, 0]
        m = min(len(mixed), n_total)
        x[:m] = mixed[:m]
        return x

    # --- for the browser --------------------------------------------------------------------
    def to_json(self) -> dict:
        """What the web timeline draws: every event, and where sounds overlap"""
        r = lambda v: round(float(v), 3)
        events = []
        for e in self.score:
            kw = {k: (r(v) if isinstance(v, float) else v) for k, v in e.kwargs.items()}
            events.append([r(e.time), kw])
        return dict(length=r(self.length), events=events,
                    together=[dict(start=r(g["start"]), end=r(g["end"]), tracks=g["tracks"])
                              for g in self.together()])
