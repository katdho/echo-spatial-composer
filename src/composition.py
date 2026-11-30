"""Cinematic fantasy/anime-inspired composition rendered through ECHO.

Run from this directory:
    python composition.py
    python composition.py --source my_sound.wav
    python composition.py --out my_mix.wav

44 bars at 150 BPM (70.4 seconds before the reverb tail), moving from A minor
to B minor.  The arrangement uses independent string, brass, flute, harp,
bass, and percussion parts rather than relying on a single lead over a pad.
"""

import argparse
from pathlib import Path

import numpy as np
import pyquist as pq

import instruments as ins
from echo import (Curve, DelaySettings, Echo, Flyby, Orbit, PolarPath, Propagation,
                  ReverbSettings, Room, Static, dsp, grain_cloud, sources)

HERE = Path(__file__).parent
FS = 44100
BPM = 150
BEAT = 60.0 / BPM
BAR = 4 * BEAT

CHORDS = {"Am": (9, 3), "F": (5, 4), "C": (0, 4), "G": (7, 4), "E": (4, 4)}
PROG = {
    "intro": ["Am", "F", "C", "G"],
    "verse": ["Am", "Am", "F", "F", "C", "G", "Am", "E"],
    "chorus": ["F", "G", "Am", "C", "F", "G", "Am", "E"],
    "bridge": ["F", "G", "F", "E"],
    "outro": ["Am", "Am", "F", "Am"],
}
# The last four bars are now a B-minor finale, not a held A-minor chord.
CHORDS["Bm"] = (11, 3)
SECTIONS = [
    ("intro", 0, 0), ("verse", 4, 0), ("chorus", 12, 0),
    ("bridge", 20, 0), ("chorus", 24, 2), ("chorus", 32, 2),
    ("outro", 40, 2),
]
N_BARS = 44

MEL = {
    "verse": [
        (0, 69, 2), (2, 72, 1), (3, 71, 1), (4, 69, 1), (5, 76, 2), (7, 74, 1),
        (8, 72, 2), (10, 69, 1), (11, 72, 1), (12, 74, 1), (13, 72, 1), (14, 69, 2),
        (16, 67, 1), (17, 72, 1), (18, 76, 2), (20, 74, 1.5), (21.5, 71, .5),
        (22, 67, 1), (23, 71, 1), (24, 72, 1), (25, 76, 1), (26, 74, 1),
        (27, 72, 1), (28, 71, 2), (30, 68, 1), (31, 71, 1)
    ],
    "chorus": [
        (0, 72, 1.5), (1.5, 72, .5), (2, 69, 1), (3, 72, 1),
        (4, 74, 1.5), (5.5, 74, .5), (6, 71, 1), (7, 74, 1),
        (8, 76, 2), (10, 74, .5), (10.5, 72, .5), (11, 74, 1),
        (12, 76, 1), (13, 79, 2), (15, 76, 1),
        (16, 81, 1.5), (17.5, 81, .5), (18, 77, 1), (19, 81, 1),
        (20, 79, 1.5), (21.5, 79, .5), (22, 74, 1), (23, 79, 1),
        (24, 76, 1), (25, 74, .5), (25.5, 72, .5), (26, 69, 1), (27, 72, 1),
        (28, 71, 1.5), (29.5, 68, .5), (30, 71, 2)
    ],
    "bridge": [(0, 72, 4), (4, 74, 4), (8, 77, 4), (12, 76, 4)],
    # A four-bar closing phrase. The final B is held for the last two beats.
    "outro": [
        (0, 81, 1), (1, 84, 1), (2, 86, 1), (3, 88, 1),
        (4, 86, 1), (5, 84, 1), (6, 81, 1), (7, 79, 1),
        (8, 81, 1), (9, 84, 1), (10, 86, 1), (11, 88, 1),
        (12, 89, 1), (13, 88, 1), (14, 81, 2)
    ],
}

ARP_8 = [0, 1, 2, 3, 2, 1, 2, 1]
ARP_16 = [0, 1, 2, 3, 2, 1, 2, 3, 0, 1, 2, 3, 2, 1, 2, 1]
A_MINOR_SCALE = [0, 2, 4, 5, 7, 9, 11]


def chord_at(name, shift):
    pc, third = CHORDS[name]
    return (pc + shift) % 12, third


def bass_root(pc):
    return 40 + ((pc - 40) % 12)


def chord_tones(pc, third, low):
    root = low + ((pc - low) % 12)
    return [root, root + third, root + 7, root + 12]


def diatonic_third(midi, shift=0):
    """Return a scale-third above a melody note in the A-minor/B-minor collection."""
    base = midi - shift
    pc = base % 12
    if pc not in A_MINOR_SCALE:
        return None
    degree = A_MINOR_SCALE.index(pc)
    next_pc = A_MINOR_SCALE[(degree + 2) % len(A_MINOR_SCALE)]
    octave = base // 12
    target = 12 * octave + next_pc
    if next_pc <= pc:
        target += 12
    return target + shift


def build_events():
    names = ("lead", "lead2", "harmony", "flute", "horns", "cello",
             "pad", "bass", "drums", "arp_a", "arp_b")
    ev = {name: [] for name in names}
    snare_seed = 0

    def add_drum(t, kind, vel=1.0, seed=0):
        ev["drums"].append((t, dict(kind=kind, vel=vel, seed=seed)))

    def fill(t0, nbeats=4):
        nonlocal snare_seed
        steps = max(2, int(nbeats * 4))
        for k in range(steps):
            add_drum(t0 + k * BEAT / 4, "snare",
                     0.22 + 0.78 * k / (steps - 1), snare_seed)
            snare_seed += 1

    for name, first, shift in SECTIONS:
        prog = PROG[name]
        big = name == "chorus"
        third_chorus = first == 32
        t_sec = first * BAR

        # Main melody, with a selectively harmonized bowed-string line.
        for b, midi, beats in MEL.get(name, []):
            t = t_sec + b * BEAT
            dur = beats * BEAT * (0.96 if name != "outro" else 0.94)
            pitch = midi + shift
            ev["lead"].append((t, dict(midi=pitch, dur=dur)))

            if name in ("chorus", "outro") and beats >= 0.75:
                harmony = diatonic_third(midi, shift)
                if harmony is not None:
                    ev["harmony"].append(
                        (t, dict(midi=harmony, dur=dur * 0.92))
                    )
            if third_chorus:
                ev["lead2"].append((t, dict(midi=pitch + 12, dur=dur * 0.94)))

            # A light flute response in the gaps, not a constant doubled melody.
            if name == "chorus" and (int(b * 2) % 4 in (2, 3)):
                ev["flute"].append((
                    t + 0.38 * BEAT,
                    dict(midi=pitch + (12 if not third_chorus else 19),
                         dur=min(0.48 * BEAT, max(0.2, dur * 0.42)))
                ))

        for i, chord in enumerate(prog):
            bar = first + i
            t0 = bar * BAR
            pc, third = chord_at(chord, shift)
            root = bass_root(pc)
            tones = chord_tones(pc, third, 55)
            last = i == len(prog) - 1

            pad_dur = BAR + (1.0 if name == "outro" and last else 0.35)
            ev["pad"].append((t0, dict(midis=tones, dur=pad_dur)))

            # Bass and low-string motion.
            if name == "verse":
                for q in range(4):
                    ev["bass"].append((t0 + q * BEAT,
                                       dict(midi=root, dur=BEAT * 0.88)))
            elif big:
                for k, off in enumerate((0, 0, 12, 0, 0, 0, 12, 0)):
                    ev["bass"].append((t0 + k * BEAT / 2,
                                       dict(midi=root + off, dur=BEAT * 0.43)))
                # Eighth-note cello ostinato alternates root, fifth, and octave.
                pattern = (root, root + 7, root + 12, root + 7,
                           root, root + 7, root + 12, root + 7)
                for k, pitch in enumerate(pattern):
                    ev["cello"].append((t0 + k * BEAT / 2,
                                        dict(midi=pitch, dur=BEAT * 0.43)))
            elif name == "bridge":
                ev["bass"].append((t0, dict(midi=root, dur=BAR * 0.96)))
                # Slow, sustained cello notes keep the harmony alive under the cloud.
                ev["cello"].append((t0, dict(midi=root + 12, dur=BAR * 0.92)))
            elif name == "outro":
                if last:
                    ev["bass"].append((t0, dict(midi=root, dur=BAR + 0.7)))
                    ev["cello"].append((t0, dict(midi=root + 12, dur=BAR + 0.55)))
                else:
                    ev["bass"].append((t0, dict(midi=root, dur=BAR * 0.88)))
                    for q, pitch in enumerate((root, root + 7, root + 12, root + 7)):
                        ev["cello"].append((t0 + q * BEAT,
                                            dict(midi=pitch, dur=BEAT * 0.88)))

            # Brass answers and chord punctuation in the choruses.
            if big:
                for beat in (0, 2):
                    for tone in chord_tones(pc, third, 47)[1:]:
                        ev["horns"].append((
                            t0 + beat * BEAT,
                            dict(midi=tone + 12, dur=BEAT * 0.72)
                        ))
            elif name == "outro":
                if last:
                    # A broad B-minor chord on the final downbeat.
                    for tone in (62, 66, 71, 74):
                        ev["horns"].append((
                            t0, dict(midi=tone, dur=BAR + 0.45)
                        ))
                else:
                    for tone in chord_tones(pc, third, 47)[1:3]:
                        ev["horns"].append((
                            t0, dict(midi=tone + 12, dur=BEAT * 1.45)
                        ))

            # Drums: verse groove, bigger chorus drive, and a deliberate finale.
            if name == "intro":
                if last:
                    fill(t0)
            elif name == "verse":
                if last:
                    fill(t0)
                else:
                    for beat in (0, 2):
                        add_drum(t0 + beat * BEAT, "kick", 0.88)
                    for beat in (1, 3):
                        add_drum(t0 + beat * BEAT, "snare", 0.62, snare_seed)
                        snare_seed += 1
                    for beat in range(4):
                        add_drum(t0 + beat * BEAT, "hat", 0.42, bar * 4 + beat)
            elif big:
                for beat in (0, 1.5, 2, 3.5):
                    add_drum(t0 + beat * BEAT, "kick", 1.0)
                for beat in (1, 3):
                    add_drum(t0 + beat * BEAT, "snare", 0.88, snare_seed)
                    snare_seed += 1
                for k in range(8):
                    beat = k * 0.5
                    kind = "open" if beat == 3.5 else "hat"
                    add_drum(t0 + beat * BEAT, kind, 0.54, bar * 8 + k)
                # Occasional tom pickups add forward momentum at phrase ends.
                if i in (3, 7):
                    for k, beat in enumerate((2.5, 3.0, 3.5)):
                        add_drum(t0 + beat * BEAT, "tom", 0.48 + 0.16 * k,
                                 bar * 10 + k)
            elif name == "bridge":
                if last:
                    fill(t0)
                elif i == 0:
                    add_drum(t0, "kick", 0.58)
            elif name == "outro":
                if i == 0:
                    add_drum(t0, "kick", 0.88)
                    add_drum(t0, "crash", 0.68, 20)
                elif i == 1:
                    for k, beat in enumerate((2, 3)):
                        add_drum(t0 + beat * BEAT, "tom", 0.55 + 0.12 * k, 40 + k)
                elif i == 2:
                    for k, beat in enumerate((0, 1, 2, 3)):
                        add_drum(t0 + beat * BEAT, "tom", 0.50 + 0.12 * k, 50 + k)
                elif last:
                    add_drum(t0, "impact", 0.95, 77)
                    add_drum(t0, "crash", 1.0, 78)
                    add_drum(t0 + 2 * BEAT, "tom", 0.38, 79)

            # Harp arpeggios continue in the outro and accelerate into the cadence.
            if name != "outro":
                pattern, step = (ARP_16, BEAT / 4) if big else (ARP_8, BEAT / 2)
                arp_tones = chord_tones(pc, third, 65)
                for k, idx in enumerate(pattern):
                    ev["arp_a"].append((t0 + k * step, arp_tones[idx], 0.82))
                if third_chorus:
                    low = chord_tones(pc, third, 53)
                    for k, idx in enumerate(ARP_8):
                        ev["arp_b"].append((
                            t0 + k * BEAT / 2 + BEAT / 4,
                            low[3 - idx], 1.0
                        ))
            else:
                arp_tones = chord_tones(pc, third, 65)
                pattern = ARP_16 if i >= 2 else ARP_8
                step = BEAT / (4 if i >= 2 else 2)
                for k, idx in enumerate(pattern):
                    ev["arp_a"].append((
                        t0 + k * step, arp_tones[idx], 0.88 if i < 3 else 1.0
                    ))

    return ev


def _audio(y):
    return pq.Audio(np.asarray(y, dtype=np.float32), FS)


def render_stem(events, inst):
    return pq.Score(sorted(events, key=lambda event: event[0])).render(inst)


def pluck_stem(notes, t60, damping, fc):
    """Karplus-Strong harp, darkened slightly after rendering."""
    if not notes:
        return _audio(np.zeros(1, dtype=np.float32))
    audio = sources.pluck_line(sorted(notes), t60=t60, damping=damping,
                               pick_position=0.15)
    y = np.asarray(audio.as_mono().samples[:, 0], dtype=np.float64)
    alpha = dsp.cutoff_to_alpha(fc, FS)
    return _audio(dsp.one_pole(dsp.one_pole(y, alpha), alpha))


def cloud_source(path):
    """Bridge material: a user recording or a synthesized Fmaj7 string chord."""
    if path:
        return pq.Audio.from_file(str(path))
    return _audio(ins.pad_chord([53, 57, 60, 64], 5.0, fc=2600.0))


def build_scene(source_path=None):
    ev = build_events()
    e = Echo(fs=FS)
    e.room = Room(width=20, depth=16, absorption=0.3)
    e.reverb = ReverbSettings(kind="fdn", t60=3.5, damping=0.32, level_db=-8.5)
    e.delay = DelaySettings(enabled=True, time=0.75 * BEAT,
                            feedback=0.28, level_db=-17.0)

    still = Propagation(doppler=0.0, air_absorption=0.5)
    gentle = Propagation(doppler=0.2, air_absorption=1.5)

    stems = {
        "lead": render_stem(ev["lead"],
                            lambda midi, dur: _audio(ins.lead(midi, dur))),
        "lead2": render_stem(ev["lead2"],
                             lambda midi, dur: _audio(ins.lead(midi, dur))),
        "harmony": render_stem(ev["harmony"],
                               lambda midi, dur: _audio(ins.violin(midi, dur))),
        "flute": render_stem(ev["flute"],
                             lambda midi, dur: _audio(ins.flute(midi, dur))),
        "horns": render_stem(ev["horns"],
                             lambda midi, dur: _audio(ins.horn(midi, dur))),
        "cello": render_stem(ev["cello"],
                             lambda midi, dur: _audio(ins.cello(midi, dur))),
        "pad": render_stem(ev["pad"],
                           lambda midis, dur: _audio(ins.pad_chord(midis, dur))),
        "bass": render_stem(ev["bass"],
                            lambda midi, dur: _audio(ins.bass_note(midi, dur))),
        "drums": render_stem(ev["drums"],
                             lambda kind, vel, seed=0: _audio(ins.drum_hit(kind, vel, seed))),
        "arp_a": pluck_stem(ev["arp_a"], t60=1.55, damping=0.38, fc=5200.0),
        "arp_b": pluck_stem(ev["arp_b"], t60=1.9, damping=0.48, fc=3600.0),
    }

    # Foreground: melody and rhythmic foundation.
    e.add_source(stems["lead"], "lead", motion=Static(0, 2.5), loop=False,
                 gain_db=-1.5, send=0.24, prop=still)
    e.add_source(stems["lead2"], "octave lead", motion=Orbit(radius=3, speed=0.03),
                 loop=False, gain_db=-10, send=0.38, prop=gentle)
    e.add_source(stems["harmony"], "bowed harmony", motion=Orbit(radius=2.8, speed=-0.025),
                 loop=False, gain_db=-7.5, send=0.48, prop=gentle)
    e.add_source(stems["flute"], "flute responses", motion=Orbit(radius=6, speed=0.045),
                 loop=False, gain_db=-9.5, send=0.52, prop=gentle)
    e.add_source(stems["horns"], "French horns", motion=Static(-3.0, 2.0),
                 loop=False, gain_db=-7.5, send=0.42, prop=gentle)
    e.add_source(stems["drums"], "orchestral percussion", motion=Static(0, 2.0),
                 loop=False, gain_db=-3.5, send=0.12, prop=still)
    e.add_source(stems["bass"], "bass", motion=Static(0, 1.5), loop=False,
                 gain_db=-4.5, send=0.04, prop=still)

    # Moving inner voices: cello ostinato, wide string pad, and opposing harps.
    e.add_source(stems["cello"], "low strings", motion=Orbit(radius=4.0, speed=0.018),
                 loop=False, gain_db=-7.0, send=0.34, prop=gentle)
    e.add_source(stems["pad"], "string pad", motion=Orbit(radius=7, speed=0.02),
                 loop=False, gain_db=-11, send=0.62, prop=gentle)
    e.add_source(stems["arp_a"], "harp", motion=Orbit(radius=4.5, speed=0.07),
                 loop=False, gain_db=-8.5, send=0.48, prop=gentle)
    e.add_source(stems["arp_b"], "counter harp",
                 motion=Orbit(radius=5.5, speed=-0.06, phase=3.14),
                 loop=False, gain_db=-9.5, send=0.52, prop=gentle)

    # Bridge: granular strings spiral inward while the filtered-noise riser grows.
    t_b, n_b = 20 * BAR, 4 * BAR
    cloud = grain_cloud(
        cloud_source(source_path), n_b, fs=FS,
        grain_ms=Curve([(0, 140), (n_b, 38)], "smoothstep"),
        density=Curve([(0, 8), (n_b, 95)], "smoothstep"),
        position=Curve([(0, 0.1), (n_b, 0.8)]),
        position_jitter=0.03, pitch_spread=0.08,
        pitches=[-12, 0, 0, 12], reverse_prob=0.15, seed=7
    )
    e.add_source(
        cloud, "granular cloud", start=t_b, loop=False, send=0.82, prop=gentle,
        motion=PolarPath(
            distance=Curve([(t_b, 14), (t_b + n_b, 3)], "smoothstep"),
            azimuth=Curve([(t_b, 270), (t_b + n_b, 630)])
        ),
        automation={"gain_db": Curve([(t_b, -23), (t_b + n_b, -7)], "smoothstep")}
    )
    for name, start, secs, seed in (
        ("riser (intro)", 2 * BAR, 2 * BAR, 3),
        ("riser (bridge)", t_b, n_b, 5),
        ("riser (finale)", 38 * BAR, 2 * BAR, 11),
    ):
        e.add_source(
            _audio(ins.riser(secs, seed=seed)), name, start=start, loop=False,
            gain_db=-9.5, send=0.38,
            motion=Flyby(-30, 3, 30, 3, duration=secs, start=start)
        )
    return e


def finish(audio):
    """Soft clipping, gentle low-pass, short fade-in and a longer final tail."""
    y = np.asarray(audio.samples, dtype=np.float64)
    y /= np.max(np.abs(y)) + 1e-12
    y = np.tanh(2.0 * y) / np.tanh(2.0)
    alpha = dsp.cutoff_to_alpha(12000.0, FS)
    for channel in range(y.shape[1]):
        for _ in range(2):
            y[:, channel] = dsp.one_pole(y[:, channel], alpha)
    fade_in = min(int(0.05 * FS), len(y))
    fade_out = min(int(3.0 * FS), len(y))
    y[:fade_in] *= np.linspace(0, 1, fade_in)[:, None]
    y[-fade_out:] *= np.linspace(1, 0, fade_out)[:, None]
    return pq.Audio(y.astype(np.float32), FS).normalize(
        peak_dbfs=-1.0, in_place=False
    )


def check_submission(path):
    import soundfile as sf
    x, fs = sf.read(str(path), always_2d=True)
    info = sf.info(str(path))
    peak_db = 20 * np.log10(max(np.max(np.abs(x)), 1e-12))
    duration = len(x) / fs
    quiet = np.abs(x).max(axis=1) < 10 ** (-60 / 20)
    longest = run = 0
    for is_quiet in quiet:
        run = run + 1 if is_quiet else 0
        longest = max(longest, run)
    checks = {
        "stereo": x.shape[1] == 2,
        "44.1/48 kHz": fs in (44100, 48000),
        "16/24-bit": info.subtype in ("PCM_16", "PCM_24"),
        "peak in [-3, 0] dBFS": -3.0 <= peak_db <= 0.0,
        "60-120 s": 60.0 <= duration <= 120.0,
        "no silence > 5 s": longest / fs <= 5.0,
    }
    print(f"  {duration:.1f} s, {fs} Hz, {x.shape[1]} ch, "
          f"{info.subtype}, peak {peak_db:.2f} dBFS")
    for name, ok in checks.items():
        print(f"  [{'ok' if ok else 'FAIL'}] {name}")
    return all(checks.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=None,
                        help="audio file for the bridge's granular cloud")
    parser.add_argument("--out", default=str(HERE / "composition.wav"))
    args = parser.parse_args()

    scene = build_scene(args.source)
    audio = finish(scene.render(N_BARS * BAR))
    audio.write(args.out)
    print(f"wrote {args.out}")
    check_submission(args.out)
