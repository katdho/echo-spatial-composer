"""composition.py: renders composition.wav for the Final Composition Project

    python composition.py                        # render composition.wav
    python composition.py --source my_sound.wav  # use a recording for the bridge's granular cloud

An original fantasy / anime-opening style piece: a memorable lead melody, driving drums and
bass, a string pad, a harp arpeggio, a build into a key change, and ECHO placing every layer
in space. 150 BPM, A minor, lifting up a whole step to B minor for the last chorus.

Form (4/4, 1 bar = 1.6 s, 44 bars = 70.4 s plus the reverb tail):
    bars  0- 3  intro     harp arpeggio + pad, noise riser, snare roll
    bars  4-11  verse     lead melody, bass, light drums
    bars 12-19  chorus    full drums, driving bass, 16th-note harp, big lead melody
    bars 20-23  bridge    drums drop out, granular cloud + riser build
    bars 24-31  chorus    same melody, up a whole step (B minor)
    bars 32-39  chorus    adds an octave lead and a counter-harp
    bars 40-43  outro     final chord, long lead note

How the pieces are made (for COMPOSITION.md):
    instruments.py   additive synth lead / pad / bass, drum synthesis, filter-sweep riser
    echo/            ECHO: spatialization, room, reverb, delay, automation, granular synthesis
    sources.pluck_line   Karplus-Strong harp (a pq.Score of notes)
    every stem below is rendered with pq.Score(...).render(instrument)
"""

import argparse
from pathlib import Path

import numpy as np
import pyquist as pq

import instruments as ins
print("Imported instruments from:", ins.__file__)
print("Available functions:", [x for x in dir(ins) if not x.startswith("_")])
from echo import (Curve, DelaySettings, Echo, Flyby, Orbit, PolarPath, Propagation, ReverbSettings,
                  Room, Static, dsp, grain_cloud, sources)

HERE = Path(__file__).parent
FS = 44100
BPM = 150
BEAT = 60.0 / BPM
BAR = 4 * BEAT


# ---------------------------------------------------------------------------
# Harmony and melody (MIDI numbers; 69 = A4). All melodies are written in A minor
# and transposed per section.
# ---------------------------------------------------------------------------

CHORDS = {"Am": (9, 3), "F": (5, 4), "C": (0, 4), "G": (7, 4), "E": (4, 4)}   # root pitch class, third

PROG = {
    "intro":   ["Am", "F", "C", "G"],
    "verse":   ["Am", "Am", "F", "F", "C", "G", "Am", "E"],
    "chorus":  ["F", "G", "Am", "C", "F", "G", "Am", "E"],
    "bridge":  ["F", "G", "F", "E"],
    "outro":   ["Am", "Am", "Am", "Am"],
}
# (name, first bar, key shift in semitones)
SECTIONS = [("intro", 0, 0), ("verse", 4, 0), ("chorus", 12, 0), ("bridge", 20, 0),
            ("chorus", 24, 2), ("chorus", 32, 2), ("outro", 40, 2)]
N_BARS = 44

# (beat in section, midi pitch, length in beats)
MEL = {
    "verse": [(0, 69, 2), (2, 72, 1), (3, 71, 1),   (4, 69, 1), (5, 76, 2), (7, 74, 1),
              (8, 72, 2), (10, 69, 1), (11, 72, 1), (12, 74, 1), (13, 72, 1), (14, 69, 2),
              (16, 67, 1), (17, 72, 1), (18, 76, 2), (20, 74, 1.5), (21.5, 71, .5), (22, 67, 1), (23, 71, 1),
              (24, 72, 1), (25, 76, 1), (26, 74, 1), (27, 72, 1), (28, 71, 2), (30, 68, 1), (31, 71, 1)],
    "chorus": [(0, 72, 1.5), (1.5, 72, .5), (2, 69, 1), (3, 72, 1),
               (4, 74, 1.5), (5.5, 74, .5), (6, 71, 1), (7, 74, 1),
               (8, 76, 2), (10, 74, .5), (10.5, 72, .5), (11, 74, 1),
               (12, 76, 1), (13, 79, 2), (15, 76, 1),
               (16, 81, 1.5), (17.5, 81, .5), (18, 77, 1), (19, 81, 1),
               (20, 79, 1.5), (21.5, 79, .5), (22, 74, 1), (23, 79, 1),
               (24, 76, 1), (25, 74, .5), (25.5, 72, .5), (26, 69, 1), (27, 72, 1),
               (28, 71, 1.5), (29.5, 68, .5), (30, 71, 2)],
    "bridge": [(0, 72, 4), (4, 74, 4), (8, 77, 4), (12, 76, 4)],
    "outro": [(0, 81, 14)],
}

ARP_8 = [0, 1, 2, 3, 2, 1, 2, 1]
ARP_16 = [0, 1, 2, 3, 2, 1, 2, 3, 0, 1, 2, 3, 2, 1, 2, 1]


def chord_at(name, shift):
    pc, third = CHORDS[name]
    return (pc + shift) % 12, third


def bass_root(pc):
    return 40 + ((pc - 40) % 12)


def chord_tones(pc, third, low):
    """Four chord tones (root, third, fifth, octave) starting at the first root at or above `low`"""
    b = low + ((pc - low) % 12)
    return [b, b + third, b + 7, b + 12]


# ---------------------------------------------------------------------------
# The score: build lists of timed events for each layer.
# Arpeggios are derived from the chord progression (algorithmic composition).
# ---------------------------------------------------------------------------

def build_events():
    ev = dict(lead=[], lead2=[], pad=[], bass=[], drums=[], arp_a=[], arp_b=[])
    snare_seed = 0

    def fill(t0, nbeats=4):
        nonlocal snare_seed
        steps = int(nbeats * 4)
        for k in range(steps):
            ev["drums"].append((t0 + k * BEAT / 4, dict(kind="snare", vel=0.25 + 0.75 * k / (steps - 1), seed=snare_seed)))
            snare_seed += 1

    for name, first, shift in SECTIONS:
        prog = PROG[name]
        big = name == "chorus"
        is_third_chorus = first == 32
        t_sec = first * BAR

        # --- lead melody
        for b, m, d in MEL.get(name, []):
            if name == "intro":
                continue
            t = t_sec + b * BEAT
            dur = d * BEAT * (0.97 if name != "outro" else 1.0)
            ev["lead"].append((t, dict(midi=m + shift, dur=dur)))
            if is_third_chorus:
                ev["lead2"].append((t, dict(midi=m + shift + 12, dur=dur)))

        for i, chord in enumerate(prog):
            bar = first + i
            t0 = bar * BAR
            pc, third = chord_at(chord, shift)
            last = i == len(prog) - 1

            # --- pad: one chord per bar, overlapping so there are no gaps
            ev["pad"].append((t0, dict(midis=chord_tones(pc, third, 55), dur=BAR + 0.5)))

            # --- bass
            root = bass_root(pc)
            if name == "verse":
                for q in range(4):
                    ev["bass"].append((t0 + q * BEAT, dict(midi=root, dur=BEAT * 0.9)))
            elif big:
                for k, off in enumerate([0, 0, 12, 0, 0, 0, 12, 0]):
                    ev["bass"].append((t0 + k * BEAT / 2, dict(midi=root + off, dur=BEAT * 0.45)))
            elif name == "bridge":
                ev["bass"].append((t0, dict(midi=root, dur=BAR * 0.98)))
            elif name == "outro" and i == 0:
                ev["bass"].append((t0, dict(midi=root, dur=4 * BAR * 0.98)))

            # --- drums
            if name == "intro":
                if last:
                    fill(t0)
            elif name == "verse":
                if last:
                    fill(t0)
                else:
                    for b in (0, 2):
                        ev["drums"].append((t0 + b * BEAT, dict(kind="kick", vel=0.9)))
                    for b in (1, 3):
                        ev["drums"].append((t0 + b * BEAT, dict(kind="snare", vel=0.65, seed=snare_seed)))
                        snare_seed += 1
                    for b in range(4):
                        ev["drums"].append((t0 + b * BEAT, dict(kind="hat", vel=0.5, seed=bar * 4 + b)))
            elif big:
                for b in (0, 1.5, 2, 3.5):
                    ev["drums"].append((t0 + b * BEAT, dict(kind="kick", vel=1.0)))
                for b in (1, 3):
                    ev["drums"].append((t0 + b * BEAT, dict(kind="snare", vel=0.9, seed=snare_seed)))
                    snare_seed += 1
                for k in range(8):
                    b = k * 0.5
                    kind = "open" if b == 3.5 else "hat"
                    ev["drums"].append((t0 + b * BEAT, dict(kind=kind, vel=0.6, seed=bar * 8 + k)))
            elif name == "bridge":
                if last:
                    fill(t0)
                else:
                    ev["drums"].append((t0, dict(kind="kick", vel=0.7)))
            elif name == "outro" and i == 0:
                ev["drums"].append((t0, dict(kind="kick", vel=1.0)))
            # crash on the downbeat of every new section
            if i == 0 and name != "intro" and name != "bridge":
                ev["drums"].append((t0, dict(kind="crash", vel=1.0)))

            # --- harp arpeggios, derived from the chord
            if name != "outro":
                pattern, step = (ARP_16, BEAT / 4) if big else (ARP_8, BEAT / 2)
                tones = chord_tones(pc, third, 65)
                for k, idx in enumerate(pattern):
                    ev["arp_a"].append((t0 + k * step, tones[idx], 0.9))
                if is_third_chorus:
                    low = chord_tones(pc, third, 53)
                    for k, idx in enumerate(ARP_8):
                        ev["arp_b"].append((t0 + k * BEAT / 2 + BEAT / 4, low[3 - idx], 1.2))
    return ev


# ---------------------------------------------------------------------------
# Rendering the stems with pq.Score
# ---------------------------------------------------------------------------

def _audio(y):
    return pq.Audio(np.asarray(y, dtype=np.float32), FS)


def render_stem(events, inst):
    return pq.Score(sorted(events, key=lambda e: e[0])).render(inst)


def pluck_stem(notes, t60, damping, fc):
    """Karplus-Strong harp rendered by sources.pluck_line (a pq.Score), then darkened a little"""
    a = sources.pluck_line(sorted(notes), t60=t60, damping=damping, pick_position=0.15)
    y = np.asarray(a.as_mono().samples[:, 0], dtype=np.float64)
    al = dsp.cutoff_to_alpha(fc, FS)
    return _audio(dsp.one_pole(dsp.one_pole(y, al), al))


def cloud_source(path):
    """Material for the bridge's granular cloud: your recording, or an F major-7 string chord"""
    if path:
        return pq.Audio.from_file(str(path))
    return _audio(ins.pad_chord([53, 57, 60, 64], 5.0, fc=2600.0))


# ---------------------------------------------------------------------------
# The scene: ECHO places each stem in the room
# ---------------------------------------------------------------------------

def build_scene(source_path=None):
    ev = build_events()
    e = Echo(fs=FS)
    e.room = Room(width=20, depth=16, absorption=0.3)
    e.reverb = ReverbSettings(kind="fdn", t60=3.2, damping=0.35, level_db=-9.0)
    e.delay = DelaySettings(enabled=True, time=0.75 * BEAT, feedback=0.3, level_db=-16.0)   # dotted eighth
    still = Propagation(doppler=0.0, air_absorption=0.5)
    gentle = Propagation(doppler=0.2, air_absorption=1.5)

    stems = dict(
        lead=render_stem(ev["lead"], lambda midi, dur: _audio(ins.lead(midi, dur))),
        lead2=render_stem(ev["lead2"], lambda midi, dur: _audio(ins.lead(midi, dur))),
        pad=render_stem(ev["pad"], lambda midis, dur: _audio(ins.pad_chord(midis, dur))),
        bass=render_stem(ev["bass"], lambda midi, dur: _audio(ins.bass_note(midi, dur))),
        drums=render_stem(ev["drums"], lambda kind, vel, seed=0: _audio(ins.drum_hit(kind, vel, seed))),
        arp_a=pluck_stem(ev["arp_a"], t60=1.5, damping=0.4, fc=5000.0),
        arp_b=pluck_stem(ev["arp_b"], t60=2.0, damping=0.5, fc=3500.0),
    )

    # Centre-front layers carry the tune: lead, drums, bass stay put so they stand out.
    e.add_source(stems["lead"], "lead", motion=Static(0, 2.5), loop=False, gain_db=-1, send=0.2, prop=still)
    e.add_source(stems["lead2"], "octave lead", motion=Orbit(radius=3, speed=0.03), loop=False,
                 gain_db=-9, send=0.35, prop=gentle)
    e.add_source(stems["drums"], "drums", motion=Static(0, 2.0), loop=False, gain_db=-3, send=0.08, prop=still)
    e.add_source(stems["bass"], "bass", motion=Static(0, 1.5), loop=False, gain_db=-4, send=0.03, prop=still)
    # The surrounding layers move: strings drift slowly, the harps circle in opposite directions.
    e.add_source(stems["pad"], "strings", motion=Orbit(radius=7, speed=0.02), loop=False, gain_db=-10,
                 send=0.6, prop=gentle)
    e.add_source(stems["arp_a"], "harp", motion=Orbit(radius=4.5, speed=0.07), loop=False, gain_db=-8,
                 send=0.45, prop=gentle)
    e.add_source(stems["arp_b"], "counter harp", motion=Orbit(radius=5.5, speed=-0.06, phase=3.14),
                 loop=False, gain_db=-9, send=0.5, prop=gentle)

    # Bridge: a granular cloud of strings swirls in toward the listener, with a noise riser.
    t_b, n_b = 20 * BAR, 4 * BAR
    cloud = grain_cloud(
        cloud_source(source_path), n_b, fs=FS,
        grain_ms=Curve([(0, 140), (n_b, 40)], "smoothstep"),
        density=Curve([(0, 8), (n_b, 90)], "smoothstep"),
        position=Curve([(0, 0.1), (n_b, 0.8)]),
        position_jitter=0.03, pitch_spread=0.08, pitches=[-12, 0, 0, 12], reverse_prob=0.15, seed=7)
    e.add_source(cloud, "granular cloud", start=t_b, loop=False, send=0.8, prop=gentle,
                 motion=PolarPath(distance=Curve([(t_b, 14), (t_b + n_b, 3)], "smoothstep"),
                                  azimuth=Curve([(t_b, 270), (t_b + n_b, 630)])),
                 automation={"gain_db": Curve([(t_b, -22), (t_b + n_b, -8)], "smoothstep")})
    for name, start, secs in (("riser (intro)", 2 * BAR, 2 * BAR), ("riser (bridge)", t_b, n_b)):
        e.add_source(_audio(ins.riser(secs)), name, start=start, loop=False, gain_db=-9, send=0.3,
                     motion=Flyby(-30, 3, 30, 3, duration=secs, start=start))
    return e


def finish(audio):
    """Final polish: soft clipping for punch, gentle 12 kHz low-pass, fades, normalize to -1 dBFS"""
    y = np.asarray(audio.samples, dtype=np.float64)
    y = y / (np.max(np.abs(y)) + 1e-12)
    y = np.tanh(2.0 * y) / np.tanh(2.0)                      # soft clip: tames drum peaks, raises loudness
    a = dsp.cutoff_to_alpha(12000.0, FS)
    for c in range(y.shape[1]):
        for _ in range(2):
            y[:, c] = dsp.one_pole(y[:, c], a)
    fin, fout = int(0.05 * FS), int(3.0 * FS)
    y[:fin] *= np.linspace(0, 1, fin)[:, None]
    y[-fout:] *= np.linspace(1, 0, fout)[:, None]
    return pq.Audio(y.astype(np.float32), FS).normalize(peak_dbfs=-1.0, in_place=False)


# ---------------------------------------------------------------------------
# Submission checks (mirror the Gradescope autograder rules)
# ---------------------------------------------------------------------------

def check_submission(path):
    import soundfile as sf
    x, fs = sf.read(str(path), always_2d=True)
    info = sf.info(str(path))
    peak_db = 20 * np.log10(max(np.max(np.abs(x)), 1e-12))
    dur = len(x) / fs
    quiet = np.abs(x).max(axis=1) < 10 ** (-60 / 20)        # below -60 dBFS counts as silence here
    longest, run = 0, 0
    for q in quiet:
        run = run + 1 if q else 0
        longest = max(longest, run)
    checks = {
        "stereo": x.shape[1] == 2,
        "44.1/48 kHz": fs in (44100, 48000),
        "16/24-bit": info.subtype in ("PCM_16", "PCM_24"),
        "peak in [-3, 0] dBFS": -3.0 <= peak_db <= 0.0,
        "60-120 s": 60.0 <= dur <= 120.0,
        "no silence > 5 s": longest / fs <= 5.0,
    }
    print(f"  {dur:.1f} s, {fs} Hz, {x.shape[1]} ch, {info.subtype}, peak {peak_db:.2f} dBFS")
    for k, ok in checks.items():
        print(f"  [{'ok' if ok else 'FAIL'}] {k}")
    return all(checks.values())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=None, help="audio file for the bridge's granular cloud")
    ap.add_argument("--out", default=str(HERE / "composition.wav"))
    args = ap.parse_args()

    e = build_scene(args.source)
    audio = finish(e.render(N_BARS * BAR))
    audio.write(args.out)
    print(f"wrote {args.out}")
    check_submission(args.out)