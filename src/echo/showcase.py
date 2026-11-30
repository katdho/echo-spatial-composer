"""showcase.py: the finished composition, as sounds and a scene for the web panel

`composition.py` (in the project folder, next to app.py) holds the piece itself.
This module exposes it to the browser UI in three ways:

  preset()    the whole piece as one finished scene ("Option 1"), every part a
              separate source with its position, reverb send, and gain/send
              keyframes, so any of them can be changed on the map
  kinds()     every part and instrument as a card under "Build your own"
  make(...)   the audio behind those cards

Parts ("part_*") play the real material from the composition. Instruments
("inst_*") are four-bar loops of the same voices over the intro chords.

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

GROUP_PARTS = "Composition parts (the real material, 75 s)"
GROUP_INSTRUMENTS = "Instruments (4-bar loops)"

# One row per part of the piece. `stem` is composition.STEM_NAMES; `gain` is the
# fixed level used when the part has no gain keyframes (see composition.GAIN_BARS).
PARTS = [
    dict(id="lead", stem="lead", label="Lead melody", gain=-1.5, send=0.24, prop=STILL,
         move=dict(motion="Static", x=0, y=2.5), curve="lead", send_curve=True,
         blurb="The detuned, vibrato lead that carries the tune."),
    dict(id="octave_horn", stem="lead2", label="Octave horn", gain=-11, send=0.38, prop=GENTLE,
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
    dict(id="guitar_l", stem="guitar_l", label="Guitar (left)", gain=-10, send=0.12, prop=STILL,
         move=dict(motion="Static", x=-5.0, y=1.5), curve="guitar",
         blurb="Distorted power chords and palm-muted chugs, left take."),
    dict(id="guitar_r", stem="guitar_r", label="Guitar (right)", gain=-10, send=0.12, prop=STILL,
         move=dict(motion="Static", x=5.0, y=1.5), curve="guitar",
         blurb="The same riff, a separate take on the right."),
    dict(id="choir", stem="choir", label="Choir", gain=-10, send=0.6, prop=GENTLE,
         move=dict(motion="Orbit", x=0, y=0, radius=7, speed=0.015), curve="choir",
         blurb="Vowel-filtered \"ah\" chords from the second chorus on."),
    dict(id="ostinato", stem="ostinato", label="String ostinato", gain=-11, send=0.25, prop=STILL,
         move=dict(motion="Static", x=-3.5, y=3.0), curve="ostinato",
         blurb="Driving sixteenth-note spiccato strings."),
    dict(id="tremolo", stem="trem", label="Tremolo strings", gain=-10, send=0.45, prop=GENTLE,
         move=dict(motion="Orbit", x=0, y=0, radius=5, speed=-0.02), curve="trem",
         blurb="Fast repeated strings that build through the bridge."),
]
PART_BY_ID = {p["id"]: p for p in PARTS}

# Instrument loops: id, label, blurb, loop spec resolved in _instrument_events()
INSTRUMENTS = [
    ("lead", "Lead synth", "Bright detuned lead playing chord tones."),
    ("violin", "Violin", "Long bowed notes with vibrato."),
    ("horn", "French horn", "Warm held triads."),
    ("cello", "Cello", "A pulsing root-fifth-octave pattern."),
    ("flute", "Flute", "Airy running eighth notes."),
    ("pad", "String pad", "Wide, slow chords."),
    ("choir", "Choir", "Sustained vowel \"ah\" chords."),
    ("bass", "Bass", "Steady quarter-note roots."),
    ("guitar", "Distorted guitar", "Power-chord and palm-mute riff."),
    ("spiccato", "Spiccato strings", "Fast sixteenth-note string ostinato."),
    ("harp", "Harp", "A rising and falling plucked arpeggio."),
    ("drums", "Drum kit", "Tuned kick, snare and hi-hat groove."),
]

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
    """Catalog entries (same shape as webui.KINDS) for every part and instrument"""
    if not available():
        return []
    out = []
    for p in PARTS:
        out.append(dict(id="part_" + p["id"], label=p["label"], group=GROUP_PARTS, loop=False,
                        blurb=p["blurb"], defaults=_defaults(p)))
    out.append(dict(
        id="part_cloud", label="Granular string cloud", group=GROUP_PARTS, loop=False,
        blurb="The bridge's grains of string chords. Start it at 32 s to hear it where it belongs.",
        defaults=dict(motion="Orbit", x=0, y=0, radius=6, speed=0.1, gain=-7, send=0.82, **GENTLE)))
    out.append(dict(
        id="part_riser", label="Noise riser", group=GROUP_PARTS, loop=False,
        blurb="Filtered noise that sweeps up and across the room. Four bars long.",
        defaults=dict(motion="Flyby", x=0, y=3, radius=30, pass_time=6.5, gain=-9.5, send=0.38)))
    for key, label, blurb in INSTRUMENTS:
        out.append(dict(
            id="inst_" + key, label=label, group=GROUP_INSTRUMENTS, loop=True, blurb=blurb,
            defaults=dict(motion="Orbit", x=0, y=0, radius=3.5, speed=0.05, gain=-3, send=0.35, **GENTLE)))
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


def make(kind: str, arg: str = ""):
    """A pq.Audio for a "part_*" or "inst_*" kind"""
    c = _composition()
    if c is None:
        raise ValueError("composition.py was not found next to the echo folder")
    key = kind.split("_", 1)[1]
    if kind.startswith("inst_"):
        return _instrument(c, key)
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


def _instrument_events(c, key, tl):
    """(events, voice function) for a four-bar loop on the intro chords (Am F C G)"""
    B, BAR = c.BEAT, c.BAR
    ev = []

    def bars():
        for i in range(4):
            t0 = i * BAR
            yield i, t0, tl.at(t0 + 0.01)

    if key == "lead":
        for _, t0, ch in bars():
            for k, idx in enumerate((0, 1, 2, 1)):
                ev.append((t0 + k * B, dict(midi=ch.voice(64)[idx], dur=0.95 * B)))
    elif key == "violin":
        for _, t0, ch in bars():
            for k, idx in enumerate((0, 2)):
                ev.append((t0 + 2 * k * B, dict(midi=ch.voice(60)[idx], dur=1.9 * B)))
    elif key == "horn":
        for _, t0, ch in bars():
            for m in ch.voice(55)[:3]:
                ev.append((t0, dict(midi=m, dur=0.95 * BAR)))
    elif key == "cello":
        for _, t0, ch in bars():
            for k, off in enumerate((0, 7, 12, 7)):
                ev.append((t0 + k * B, dict(midi=ch.bass_root() + off, dur=0.88 * B)))
    elif key == "flute":
        for _, t0, ch in bars():
            for k, idx in enumerate(c.ARP_8):
                ev.append((t0 + k * B / 2, dict(midi=ch.voice(70)[min(idx, 2)], dur=0.45 * B)))
    elif key == "pad":
        for _, t0, ch in bars():
            v = ch.voice(55)
            ev.append((t0, dict(midis=v[:3] + [v[0] + 12], dur=BAR + 0.15, attack=0.38, release=0.3)))
    elif key == "choir":
        for _, t0, ch in bars():
            for m in ch.voice(57)[:3]:
                ev.append((t0, dict(midi=m, dur=BAR + 0.15)))
    elif key == "bass":
        for _, t0, ch in bars():
            for k in range(4):
                ev.append((t0 + k * B, dict(midi=ch.bass_root(), dur=0.88 * B)))
    elif key == "guitar":
        for _, t0, ch in bars():
            for beat, kind, beats in c.GUITAR_RIFF:
                ev.append((t0 + beat * B, dict(midi=ch.bass_root(), dur=beats * B * 0.95,
                                               mute=kind == "mute", power=kind == "power")))
    elif key == "spiccato":
        for _, t0, ch in bars():
            for k, idx in enumerate([0, 2, 1, 2] * 4):
                ev.append((t0 + k * B / 4, dict(midi=ch.voice(55)[idx], dur=B / 4 * 0.95)))
    elif key == "drums":
        seed = 0
        for i, t0, _ in bars():
            for beat in (0, 2):
                ev.append((t0 + beat * B, dict(kind="kick", vel=0.88, pitch=c.TONIC_LOW)))
            for beat in (1, 3):
                ev.append((t0 + beat * B, dict(kind="snare", vel=0.62, seed=seed)))
                seed += 1
            for k in range(8):
                ev.append((t0 + k * B / 2, dict(kind="hat", vel=0.42, seed=i * 8 + k)))
    else:
        raise ValueError(f"Unknown instrument '{key}'.")
    return ev


_INSTRUMENT_VOICE = dict(lead="lead", violin="harmony", horn="horns", cello="cello", flute="flute",
                         pad="pad", choir="choir", bass="bass", spiccato="ostinato", drums="drums")


def _instrument(c, key):
    tl, _ = _events()
    n = int(4 * c.BAR * c.FS)                              # exactly four bars, so it loops cleanly
    if key == "harp":
        notes = [(i * c.BAR + k * c.BEAT / 2, int(tl.at(i * c.BAR + 0.01).voice(60)[idx]), 0.9)
                 for i in range(4) for k, idx in enumerate(c.ARP_8)]
        audio = c.pluck_stem(notes, t60=1.55, damping=0.38, fc=3800.0)
    elif key == "guitar":
        audio = c.render_stem(_instrument_events(c, key, tl), lambda midi, dur, mute, power: c._audio(
            c.ins.guitar(midi, dur, mute=mute, power=power, seed=1)))
    else:
        audio = c.render_stem(_instrument_events(c, key, tl), c.STEM_VOICES[_INSTRUMENT_VOICE[key]])
    y = np.asarray(audio.as_mono().samples[:, 0], dtype=np.float32)
    return c._audio(np.pad(y, (0, max(0, n - len(y))))[:n])


def warm_up():
    """Render every part of the full composition now, so the first Render is quick"""
    if not available():
        return
    for k in kinds():
        if k["group"] == GROUP_PARTS:
            try:
                from . import webui
                webui.make_audio(k["id"], "4:5" if k["id"] == "part_riser" else "")
            except Exception:
                pass
    for arg in ("2:3", "4:5", "2:11"):
        try:
            from . import webui
            webui.make_audio("part_riser", arg)
        except Exception:
            pass
