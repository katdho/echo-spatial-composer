"""composition.py: renders composition.wav for the Final Composition Project

    python composition.py                       # synthetic sources only
    python composition.py --source my_sound.wav # granulate your own recording (<5 s samples
                                                # must be cited in COMPOSITION.md)
Writes composition.wav next to this file and prints a check against the submission rules.

Everything is in A minor pentatonic (A C D E G), so any combination of layers is consonant.
Form (about 76 s + reverb tail):
    0-14 s    A  a sub-bass swell and a granular cloud fade in far away
    14-36 s   B  plucked arpeggio fades in and orbits; the cloud drifts closer
    36-52 s   C  a second, higher arpeggio joins (twice as slow, on the same grid)
    52-66 s   D  flyby marks the peak; cloud is densest
    66-76 s   E  everything fades into reverb
"""

import argparse
from pathlib import Path

import numpy as np
import pyquist as pq

from echo import (Curve, DelaySettings, Echo, Flyby, Orbit, PolarPath, Propagation, ReverbSettings,
                  Room, Static, dsp, grain_cloud, sources)

HERE = Path(__file__).parent
FS = 44100
LENGTH = 76.0          # seconds of "main" scene; the reverb tail is added on top

LOW = ["A3", "C4", "D4", "E4", "G4", "A4"]       # A minor pentatonic, two registers
HIGH = ["E4", "G4", "A4", "C5", "D5", "E5"]


# ---------------------------------------------------------------------------
# Musical material (this is where your scheduler / Markov chain goes)
# ---------------------------------------------------------------------------

def phrase(start, end, step, scale, motif, rest_prob=0.2, hold=1.6, seed=0):
    """[(onset_s, pitch, duration_s), ...]: a repeating motif (indices into `scale`) that
    changes a little each time round and leaves occasional rests.

    TODO(scheduler): generate these note lists with your pq.Score scheduler or a Markov chain.
    sources.pluck_line() turns the tuples into a pq.Score and renders them.
    """
    rng = np.random.default_rng(seed)
    m, notes, t, k = list(motif), [], start, 0
    while t < end:
        if k > 0 and k % len(m) == 0 and rng.random() < 0.5:        # vary the motif
            j = int(rng.integers(len(m)))
            m[j] = int(np.clip(m[j] + rng.choice([-1, 1]), 0, len(scale) - 1))
        if rng.random() >= rest_prob:
            notes.append((t - start, scale[m[k % len(m)]], hold))
        t += step
        k += 1
    return notes


# ---------------------------------------------------------------------------
# Sounds
# ---------------------------------------------------------------------------

def mellow(audio, fc=3000.0, passes=2):
    """Darken a sound with a low-pass (12 dB/oct for passes=2). Karplus-Strong notes start from
    white noise, so they are very bright; this keeps them from sounding harsh or hissy"""
    y = np.asarray(audio.as_mono().samples[:, 0], dtype=np.float64)
    a = dsp.cutoff_to_alpha(fc, FS)
    for _ in range(passes):
        y = dsp.one_pole(y, a)
    return pq.Audio(y.astype(np.float32), FS)


def sub_bass(notes):
    """Additive sub-bass: a sine plus two quiet harmonics, with a slow attack and release.
    notes = [(onset_s, pitch, duration_s), ...], rendered through a pq.Score"""
    def inst(pitch, duration):
        if isinstance(pitch, str):
            pitch = pq.helper.pitch_name_to_pitch(pitch)
        f0 = float(pq.helper.pitch_to_frequency(pitch))
        t = np.arange(int(duration * FS)) / FS
        y = sum(a * np.sin(2 * np.pi * f0 * h * t) for h, a in ((1, 1.0), (2, 0.35), (3, 0.12)))
        atk, rel = min(1.0, duration / 3), min(1.5, duration / 3)
        env = np.minimum(1.0, t / atk) * np.minimum(1.0, (duration - t) / rel)
        return pq.Audio((y * env).astype(np.float32), FS)
    score = pq.Score([(t, {"pitch": p, "duration": d}) for t, p, d in notes])
    return score.render(inst)


def make_cloud_source(path):
    """Material for the granular cloud: your recording, or a synthetic A minor bell chord"""
    if path:
        return pq.Audio.from_file(str(path))
    chord = [(0.0, "A3", 5.0), (0.25, "E4", 5.0), (0.5, "A4", 5.0), (0.75, "C5", 5.0)]
    return mellow(sources.pluck_line(chord, t60=4.0, damping=0.4, pick_position=0.1), 3000)


# ---------------------------------------------------------------------------
# The scene
# ---------------------------------------------------------------------------

def build_scene(source_path=None):
    e = Echo(fs=FS)
    e.room = Room(width=18, depth=14, absorption=0.3)
    e.reverb = ReverbSettings(kind="fdn", t60=4.5, damping=0.4, level_db=-8.0)
    e.delay = DelaySettings(enabled=True, time=0.45, feedback=0.3, level_db=-14.0)
    e.automation = {"delay_feedback": Curve([(0, 0.25), (56, 0.25), (70, 0.55)], "smoothstep")}
    steady = Propagation(doppler=0.3, air_absorption=2.0)    # little pitch bend: keeps it in tune

    # A-E: sub-bass (additive) on A and E, dead centre, almost no reverb
    bass = sub_bass([(0, "A1", 24), (24, "E2", 24), (48, "A1", 28)])
    e.add_source(bass, "sub bass", motion=Static(0, 3.0), loop=False, send=0.1,
                 automation={"gain_db": Curve([(0, -40), (10, -9), (66, -9), (76, -30)], "smoothstep")})

    # A-E: soft Karplus-Strong drone an octave up
    drone = mellow(sources.pluck_line([(0, "A2", 24), (24, "E3", 24), (48, "A2", 28)],
                                      t60=20.0, damping=0.5), 1200)
    e.add_source(drone, "drone", motion=Static(0, 5.0), loop=False, gain_db=-12, send=0.6)

    # A-E: granular cloud. Grains only play A, an octave down, or an octave up, so it stays in key.
    cloud = grain_cloud(
        make_cloud_source(source_path), LENGTH, fs=FS,
        grain_ms=Curve([(0, 140), (30, 70), (58, 50), (76, 110)], "smoothstep"),
        density=Curve([(0, 8), (30, 35), (58, 60), (76, 8)], "smoothstep"),
        position=Curve([(0, 0.05), (76, 0.7)]),
        position_jitter=0.03, pitch_spread=0.1, pitches=[-12, 0, 0, 12],
        reverse_prob=0.1, seed=7)
    e.add_source(cloud, "cloud", loop=False, send=0.8, prop=steady,
                 motion=PolarPath(distance=Curve([(0, 14), (30, 8), (58, 5), (76, 14)], "smoothstep"),
                                  azimuth=Curve([(0, 270), (76, 630)])),
                 automation={"gain_db": Curve([(0, -34), (16, -14), (60, -12), (76, -34)], "smoothstep")})

    # B-E: arpeggio, fades in over 10 s, orbits counter-clockwise
    arp_a = phrase(14, 66, 0.3, LOW, [0, 2, 3, 5, 3, 2, 4, 3], seed=1)
    e.add_source(mellow(sources.pluck_line(arp_a, t60=2.0, damping=0.5, pick_position=0.2), 3000),
                 "arp A", motion=Orbit(radius=4, speed=0.06), start=14.0, loop=False, send=0.4, prop=steady,
                 automation={"gain_db": Curve([(14, -30), (24, -8), (52, -8), (66, -30)], "smoothstep")})

    # C-E: higher, half as fast (same grid as arp A), orbits the other way
    arp_b = phrase(36, 68, 0.6, HIGH, [5, 3, 4, 2, 3, 1, 2, 0], rest_prob=0.25, hold=2.0, seed=2)
    e.add_source(mellow(sources.pluck_line(arp_b, t60=3.0, damping=0.5), 3500),
                 "arp B", motion=Orbit(radius=5, speed=-0.045, phase=3.14), start=36.0, loop=False,
                 send=0.5, prop=steady,
                 automation={"gain_db": Curve([(36, -34), (46, -10), (60, -10), (68, -34)], "smoothstep")})

    # D: flyby marks the peak (full Doppler is the point here)
    fly = mellow(sources.pluck_line([(0, "A4", 5)], t60=5.0, damping=0.4), 3500)
    e.add_source(fly, "flyby", motion=Flyby(-25, 3, 25, 3, duration=6.0, start=52.0), start=52.0,
                 loop=False, gain_db=-4, send=0.3)
    return e


def finish(audio):
    """Final polish: gentle 7 kHz low-pass, fade in/out, normalize to -1 dBFS"""
    y = np.asarray(audio.samples, dtype=np.float64)
    a = dsp.cutoff_to_alpha(7000.0, FS)
    for c in range(y.shape[1]):
        for _ in range(2):
            y[:, c] = dsp.one_pole(y[:, c], a)
    fin, fout = int(1.0 * FS), int(4.0 * FS)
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
    ap.add_argument("--source", default=None, help="audio file to granulate")
    ap.add_argument("--out", default=str(HERE/"renders"/"composition.wav"))
    args = ap.parse_args()

    e = build_scene(args.source)
    audio = finish(e.render(LENGTH))
    audio.write(args.out)
    print(f"wrote {args.out}")
    check_submission(args.out)