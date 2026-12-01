"""showcase.py: the finished composition, as sounds and a scene for the web panel

`composition.py` (in the project folder, next to app.py) holds the piece itself.
This module exposes it to the browser UI in three ways:

  preset()    the whole piece as one finished scene ("Option 1"), every part a
              separate source with its position, reverb send, and gain/send
              keyframes, so any of them can be changed on the map
  kinds()     the sounds: "inst_*" (one card per unique instrument under "Build your own",
              a pure clip with no silence) and "part_*" (the full-length parts, hidden, used
              only by the full-composition scene)
  make(...)   the audio behind them

An "inst_*" sound is cut from the real composition material by clips.pure_clip(): the stretch
where the instrument is actually playing, with the rests and the silence before and after
removed, so every instrument appears exactly once and every card is pure sound. The "part_*"
sounds keep their silences because they have to line up with the rest of the 75 s piece.
Alternate takes of a voice (the octave horn, the right guitar, the tremolo strings) are
`hidden` as well.

If composition.py cannot be imported, available() is False and the panel simply
leaves these out.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
_lock = threading.RLock()
_state: dict = {}

STILL = dict(doppler=0, air=0.5)       # same propagation settings as composition.build_scene()
GENTLE = dict(doppler=0, air=1.5)

GROUP = "Instruments (one of each, pure sound)"

# One row per part of the piece. `stem` is composition.STEM_NAMES; `gain` is the
# fixed level used when the part has no gain keyframes (see composition.GAIN_BARS).
PARTS = [
    dict(id="lead", stem="lead", label="Lead melody", gain=-1.5, send=0.24, prop=STILL,
         move=dict(motion="Static", x=0, y=2.5), curve="lead", send_curve=True,
         blurb="The detuned, vibrato lead that carries the tune."),
    dict(id="octave_horn", stem="lead2", label="Octave horn", hidden=True, gain=-11, send=0.38, prop=GENTLE,
         move=dict(motion="Orbit", x=0, y=0, radius=3, speed=0.03),
         blurb="A horn doubling the melody an octave below. Only in the last chorus."),
    dict(id="violins", stem="harmony", label="Violin harmony", gain=-7.5, send=0.48, prop=GENTLE,
         move=dict(motion="Orbit", x=0, y=0, radius=2.8, speed=-0.025), curve="harmony",
         blurb="Thirds and sixths below the melody, voice-led through the chords."),
    dict(id="flute", stem="flute", label="Flute answers", gain=-11.5, send=0.52, prop=GENTLE,
         move=dict(motion="Orbit", x=0, y=0, radius=6, speed=0.045),
         blurb="Short flute replies in the gaps of the chorus melody."),
    dict(id="horns", stem="horns", label="French horns", gain=-7.5, send=0.42, prop=GENTLE,
         move=dict(motion="Static", x=-3.0, y=2.0), curve="horns",
         blurb="Triad stabs in the choruses and a full chord at the finale."),
    dict(id="drums", stem="drums", label="Orchestral percussion", gain=-3.5, send=0.12, prop=STILL,
         move=dict(motion="Static", x=0, y=2.0),
         blurb="Tuned kick, toms and impact, plus snare, hats and crashes."),
    dict(id="bass", stem="bass", label="Bass", gain=-7.0, send=0.04, prop=STILL,
         move=dict(motion="Static", x=0, y=1.5),
         blurb="Punchy root notes that follow the chords."),
    dict(id="cello", stem="cello", label="Low strings", gain=-7.0, send=0.34, prop=GENTLE,
         move=dict(motion="Orbit", x=0, y=0, radius=4.0, speed=0.018), curve="cello",
         blurb="Cello ostinato and held roots."),
    dict(id="pad", stem="pad", label="String pad", gain=-11, send=0.62, prop=GENTLE,
         move=dict(motion="Orbit", x=0, y=0, radius=7, speed=0.02), curve="pad",
         blurb="Wide voice-led string chords under everything."),
    dict(id="harp", stem="arp_a", label="Harp", gain=-7, send=0.35, prop=GENTLE,
         move=dict(motion="Orbit", x=0, y=0, radius=4.5, speed=0.05),
         blurb="Plucked-string arpeggios and flourishes between phrases."),
    dict(id="guitar_l", stem="guitar_l", label="Guitar (left)", card="Distorted guitar", gain=-10, send=0.12, prop=STILL,
         move=dict(motion="Static", x=-5.0, y=1.5), curve="guitar",
         blurb="Distorted power chords and palm-muted chugs. The full scene doubles it left and right."),
    dict(id="guitar_r", stem="guitar_r", label="Guitar (right)", hidden=True, gain=-10, send=0.12, prop=STILL,
         move=dict(motion="Static", x=5.0, y=1.5), curve="guitar",
         blurb="The same riff, a separate take on the right."),
    dict(id="choir", stem="choir", label="Choir", gain=-10, send=0.6, prop=GENTLE,
         move=dict(motion="Orbit", x=0, y=0, radius=7, speed=0.015), curve="choir",
         blurb="Vowel-filtered \"ah\" chords from the second chorus on."),
    dict(id="ostinato", stem="ostinato", label="String ostinato", card="Spiccato strings", gain=-11, send=0.25, prop=STILL,
         move=dict(motion="Static", x=-3.5, y=3.0), curve="ostinato",
         blurb="Driving sixteenth-note spiccato strings (also the tremolo in the bridge)."),
    dict(id="tremolo", stem="trem", label="Tremolo strings", hidden=True, gain=-10, send=0.45, prop=GENTLE,
         move=dict(motion="Orbit", x=0, y=0, radius=5, speed=-0.02), curve="trem",
         blurb="Fast repeated strings that build through the bridge."),
]
PART_BY_ID = {p["id"]: p for p in PARTS}

# One row per unique instrument offered under "Build your own". `part` is the PARTS id (or
# "cloud" / "riser") the clip is cut from. Only one take of each voice: no second guitar, no
# octave horn, no tremolo (those are the same instruments again).
INSTRUMENTS = [
    dict(id="lead", part="lead", label="Lead synth", loop=True,
         blurb="A bright, slightly detuned lead with a slow vibrato."),
    dict(id="violins", part="violins", label="Violins", loop=True,
         blurb="Bowed strings playing in thirds and sixths."),
    dict(id="flute", part="flute", label="Flute", loop=True,
         blurb="Short, airy flute notes."),
    dict(id="horns", part="horns", label="French horns", loop=True,
         blurb="Warm brass chords."),
    dict(id="cello", part="cello", label="Cello", loop=True,
         blurb="Low, dark bowed strings."),
    dict(id="spiccato", part="ostinato", label="Spiccato strings", loop=True,
         blurb="Short, bouncing bowed strings."),
    dict(id="pad", part="pad", label="String pad", loop=True,
         blurb="Slow, wide string chords that swell and hold."),
    dict(id="choir", part="choir", label="Choir", loop=True,
         blurb="Soft \"ah\" voices."),
    dict(id="harp", part="harp", label="Harp", loop=True,
         blurb="Plucked strings ringing out one after another."),
    dict(id="guitar", part="guitar_l", label="Distorted guitar", loop=True,
         blurb="Heavy power chords and palm-muted chugs."),
    dict(id="bass", part="bass", label="Bass", loop=True,
         blurb="Punchy low notes that anchor a scene."),
    dict(id="drums", part="drums", label="Percussion", loop=True,
         blurb="Kick, toms, snare, hi-hats and crashes."),
    dict(id="cloud", part="cloud", label="Granular string cloud", loop=True,
         blurb="Hundreds of tiny grains of string chords, shimmering."),
    dict(id="riser", part="riser", label="Noise riser", loop=False,
         blurb="Filtered noise sweeping upward. Good for a fly-by."),
]
INSTRUMENT_BY_ID = {i["id"]: i for i in INSTRUMENTS}
CLOUD_DEFAULTS = dict(motion="Orbit", x=0, y=0, radius=6, speed=0.1, gain=-7, send=0.82, **GENTLE)
RISER_DEFAULTS = dict(motion="Flyby", x=0, y=3, radius=30, pass_time=6.5, gain=-9.5, send=0.38)

# ---------------------------------------------------------------------------- loading


def _composition():
    """composition.py as a module, or None if it is not next to the echo package"""
    with _lock:
        if "comp" not in _state:
            if str(ROOT) not in sys.path:
                sys.path.insert(0, str(ROOT))
            try:
                import composition
                _state["comp"] = composition
            except Exception:                              # missing file or dependency
                _state["comp"] = None
        return _state["comp"]


def available() -> bool:
    return _composition() is not None


def _events():
    """(timeline, event lists), built once"""
    with _lock:
        if "events" not in _state:
            c = _composition()
            tl = c.build_timeline()
            _state["events"] = (tl, c.build_events(tl))
        return _state["events"]


# ---------------------------------------------------------------------------- catalog


def _defaults(spec):
    d = dict(spec["move"])
    d.update(gain=spec["gain"], send=spec["send"], **spec["prop"])
    return d


def kinds() -> list:
    """Catalog entries (same shape as webui.KINDS).

    "inst_*": one visible card per unique instrument, a pure clip with no silence.
    "part_*": the full-length parts the full-composition scene is built from, all hidden."""
    if not available():
        return []
    out = []
    for i in INSTRUMENTS:
        if i["part"] == "cloud":
            d = dict(CLOUD_DEFAULTS)
        elif i["part"] == "riser":
            d = dict(RISER_DEFAULTS)
        else:
            d = _defaults(PART_BY_ID[i["part"]])
        out.append(dict(id="inst_" + i["id"], label=i["label"], group=GROUP, loop=i["loop"],
                        blurb=i["blurb"], defaults=d))
    for p in PARTS:
        out.append(dict(id="part_" + p["id"], label=p.get("card", p["label"]), group=GROUP, loop=False,
                        hidden=True, blurb=p["blurb"], defaults=_defaults(p)))
    out.append(dict(id="part_cloud", label="Granular string cloud", group=GROUP, loop=False, hidden=True,
                    blurb="The bridge's grains of string chords. Start it at 32 s to hear it where it belongs.",
                    defaults=dict(CLOUD_DEFAULTS)))
    out.append(dict(id="part_riser", label="Noise riser", group=GROUP, loop=False, hidden=True,
                    blurb="Filtered noise that sweeps up and across the room. Four bars long.",
                    defaults=dict(RISER_DEFAULTS)))
    return out


def _round(v, n=3):
    return round(float(v), n)


def preset() -> dict | None:
    """The finished piece as a scene, in the same format as webui.PRESETS"""
    c = _composition()
    if c is None:
        return None
    bar = c.BAR
    sources = []

    for p in PARTS:
        pts = c.GAIN_BARS.get(p.get("curve"))
        src = dict(kind="part_" + p["id"], name=p["label"], **p["move"], send=p["send"],
                   gain=pts[0][1] if pts else p["gain"], **p["prop"])
        auto = {}
        if pts:
            auto["gain"] = [[_round(b * bar), v, "smoothstep"] for b, v in pts]
        if p.get("send_curve"):
            auto["send"] = [[_round(b * bar), v, "smoothstep"] for b, v in c.LEAD_SEND_BARS]
        if auto:
            src["automation"] = auto
        sources.append(src)

    # Bridge: granular cloud on a spiral path, gain rising from -23 to -7 dB
    t_b, n_b = c.BRIDGE_START, c.BRIDGE_LEN
    times = np.arange(t_b, t_b + n_b + 0.05, 0.1)
    xs, ys = c.cloud_motion()(times)
    sources.append(dict(
        kind="part_cloud", name="Granular string cloud", motion="Static", x=0, y=0,
        path=[[_round(t), _round(x), _round(y)] for t, x, y in zip(times, xs, ys)],
        start=_round(t_b), gain=-23, send=0.82, **GENTLE,
        automation=dict(gain=[[_round(t_b), -23, "smoothstep"], [_round(t_b + n_b), -7, "smoothstep"]])))

    # Three risers, each sweeping left to right across the room
    for name, bars, start_bar, seed in (("Riser (intro)", 2, 2, 3), ("Riser (bridge)", 4, 20, 5),
                                        ("Riser (finale)", 2, 42, 11)):
        sources.append(dict(kind="part_riser", arg=f"{bars}:{seed}", name=name, motion="Flyby",
                            x=0, y=3, radius=30, pass_time=_round(bars * bar), start=_round(start_bar * bar),
                            gain=-9.5, send=0.38))

    return dict(
        id="composition", label="Full composition", length=75,
        blurb="The whole piece, 46 bars from A minor to B minor. Every instrument is its own sound: "
              "move it on the map, change its volume or reverb, or edit its keyframes.",
        master=True,
        room=dict(enabled=True, width=20, depth=16, absorption=0.3),
        reverb=dict(enabled=True, kind="fdn", t60=3.5, damping=0.42, size=1.0, predelay=0.02, level_db=-8.5),
        delay=dict(enabled=True, time=_round(0.75 * c.BEAT), feedback=0.28, level_db=-19.0),
        sources=sources)


# ---------------------------------------------------------------------------- audio


def make_instrument(kind: str, load):
    """A pq.Audio for an "inst_*" kind: the instrument's part with the silence cut out.

    `load(kind, arg)` returns the part's audio (webui.make_audio, so the full-length part is
    cached and shared with the full-composition scene)."""
    from .clips import pure_clip
    c = _composition()
    if c is None:
        raise ValueError("composition.py was not found next to the echo folder")
    key = kind.split("_", 1)[1]
    if key not in INSTRUMENT_BY_ID:
        raise ValueError(f"Unknown instrument '{kind}'.")
    part = INSTRUMENT_BY_ID[key]["part"]
    full = load("part_" + part, "4:5" if part == "riser" else "")
    return c._audio(pure_clip(full.as_mono().samples[:, 0], full.sample_rate))


def make(kind: str, arg: str = ""):
    """A pq.Audio for a "part_*" kind"""
    c = _composition()
    if c is None:
        raise ValueError("composition.py was not found next to the echo folder")
    key = kind.split("_", 1)[1]
    if key == "cloud":
        return _cloud(c)
    if key == "riser":
        bars, seed = (arg or "4:5").split(":")
        return c._audio(c.ins.riser(int(bars) * c.BAR, f_hi=6500.0, seed=int(seed)))
    if key not in PART_BY_ID:
        raise ValueError(f"Unknown part '{kind}'.")
    _, ev = _events()
    return c.render_named_stem(PART_BY_ID[key]["stem"], ev)


def _cloud(c):
    """The bridge's grain cloud, the same call as composition.build_scene()"""
    from .automation import Curve
    from .granular import grain_cloud
    tl, _ = _events()
    smooth = "smoothstep"
    n_b = c.BRIDGE_LEN
    return grain_cloud(
        c.cloud_source(None, tl), n_b, fs=c.FS,
        grain_ms=Curve([(0, 140), (n_b, 38)], smooth),
        density=Curve([(0, 8), (n_b, 95)], smooth),
        position=c.cloud_position(), position_jitter=0.01, pitch_spread=0.0,
        pitches=[-12, 0, 0, 12], reverse_prob=0.15, seed=7)


def warm_up():
    """Render every sound of the full composition now, so the first Render is quick"""
    if not available():
        return
    from . import webui
    todo = [("part_" + p["id"], "") for p in PARTS] + [("part_cloud", "")]
    todo += [("part_riser", a) for a in ("2:3", "4:5", "2:11")]
    for kind, arg in todo:
        try:
            webui.make_audio(kind, arg)
        except Exception:
            pass
