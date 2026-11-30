"""instruments.py: ECHO's built-in orchestral voices.

All voices are mono NumPy arrays at 44.1 kHz.  The sounds are deliberately
stylized orchestral approximations rather than sampled instruments:
bright bowed strings, warm horn-like brass, airy flute, low strings, and
cinematic percussion.

Every pitched voice takes a MIDI note number and lands on it exactly (vibrato
is zero-mean).  Pitched percussion (kick, tom, impact) takes an optional MIDI
`pitch` for its resting frequency so it can be tuned to the key.
"""

from __future__ import annotations
import numpy as np
import pyquist as pq
from . import dsp

FS = 44100


def midi_to_hz(m):
    """MIDI note number(s) to Hz (pyquist's equal-tempered A4 = 440 Hz)"""
    return pq.helper.pitch_to_frequency(np.asarray(m, dtype=np.float64))


def adsr(n, a=0.02, d=0.1, s=0.8, r=0.1, fs=FS):
    """Envelope n samples long; release reaches zero at the final sample."""
    if n <= 0:
        return np.zeros(0, dtype=np.float64)
    t = np.arange(n) / fs
    dur = n / fs
    a = max(a, 1e-4)
    d = max(d, 1e-4)
    r = max(1e-3, min(r, dur / 2))
    env = np.minimum(1.0, t / a)
    env *= 1.0 - (1.0 - s) * np.clip((t - a) / d, 0.0, 1.0)
    return env * np.clip((dur - t) / r, 0.0, 1.0)


def cents(c):
    return 2.0 ** (c / 1200.0)


def saw(f0, n, fs=FS, max_hz=9000.0, rolloff=1.0,
        vib_hz=0.0, vib_depth=0.0, vib_delay=0.2, phase=0.0):
    """Band-limited additive saw built from sine harmonics."""
    if n <= 0:
        return np.zeros(0, dtype=np.float64)
    t = np.arange(n) / fs
    ph = 2 * np.pi * f0 * t + phase
    if vib_depth > 0 and vib_hz > 0:
        ramp = np.clip((t - vib_delay) / 0.3, 0.0, 1.0)
        beta = vib_depth * f0 / vib_hz
        # sin (not 1-cos): the instantaneous pitch swings around f0 with zero
        # mean, so vibrato never pushes the note sharp while it fades in
        ph += beta * ramp * np.sin(2 * np.pi * vib_hz * t)
    nh = int(np.clip(max_hz // max(f0, 1.0), 1, 48))
    y = np.zeros(n, dtype=np.float64)
    for h in range(1, nh + 1):
        y += np.sin(h * ph) / h ** rolloff
    return y / (np.max(np.abs(y)) + 1e-12)


def _soft_filter(y, cutoff, fs=FS, passes=1):
    alpha = dsp.cutoff_to_alpha(cutoff, fs)
    for _ in range(passes):
        y = dsp.one_pole(y, alpha)
    return y


def lead(midi, dur, fs=FS):
    """Bright, slightly detuned fantasy lead with a singing vibrato."""
    f0 = float(midi_to_hz(midi))
    n = int(dur * fs)
    a = saw(f0 * cents(-5), n, fs, max_hz=6500, rolloff=1.25,
            vib_hz=5.4, vib_depth=0.0065, phase=0.0)
    b = saw(f0 * cents(5), n, fs, max_hz=6500, rolloff=1.25,
            vib_hz=5.6, vib_depth=0.0065, phase=1.1)
    y = _soft_filter(a + b, min(4800.0, f0 * 7), fs)
    return 0.5 * y * adsr(n, a=0.025, d=0.13, s=0.82,
                                  r=min(0.22, dur / 3), fs=fs)


def violin(midi, dur, fs=FS):
    """Bowed-string approximation: rich harmonics, slow bow attack, vibrato."""
    f0 = float(midi_to_hz(midi))
    n = int(dur * fs)
    y = 0.5 * saw(f0 * cents(-2), n, fs, max_hz=6500, rolloff=1.35,
                   vib_hz=5.2, vib_depth=0.008, vib_delay=0.12, phase=0.2)
    y += 0.5 * saw(f0 * cents(2), n, fs, max_hz=6500, rolloff=1.45,
                    vib_hz=5.35, vib_depth=0.008, vib_delay=0.12, phase=1.0)
    y = _soft_filter(y, min(4200.0, f0 * 6), fs)
    # Gentle bow-pressure movement keeps sustained notes from feeling static.
    t = np.arange(n) / fs
    bow = 0.94 + 0.06 * np.sin(2 * np.pi * 4.2 * t)
    return 0.48 * y * bow * adsr(n, a=0.075, d=0.12, s=0.88,
                                  r=min(0.24, dur / 3), fs=fs)


def horn(midi, dur, fs=FS):
    """Warm French-horn-like brass voice with a rounded, breathy onset."""
    f0 = float(midi_to_hz(midi))
    n = int(dur * fs)
    y = saw(f0, n, fs, max_hz=7500, rolloff=0.82,
            vib_hz=4.8, vib_depth=0.0025, vib_delay=0.35)
    y = _soft_filter(y, min(5200.0, f0 * 9), fs, passes=2)
    return 0.55 * y * adsr(n, a=0.10, d=0.16, s=0.84,
                            r=min(0.25, dur / 3), fs=fs)


def cello(midi, dur, fs=FS):
    """Dark bowed low-string voice for pulsing ostinatos and held roots."""
    f0 = float(midi_to_hz(midi))
    n = int(dur * fs)
    y = saw(f0, n, fs, max_hz=4200, rolloff=1.35,
            vib_hz=4.7, vib_depth=0.003, vib_delay=0.28)
    y = _soft_filter(y, 1900.0, fs, passes=2)
    return 0.58 * y * adsr(n, a=0.035, d=0.12, s=0.78,
                            r=min(0.16, dur / 3), fs=fs)


def flute(midi, dur, fs=FS):
    """Airy flute-like tone with a strong fundamental and few upper harmonics."""
    f0 = float(midi_to_hz(midi))
    n = int(dur * fs)
    t = np.arange(n) / fs
    ph = 2 * np.pi * f0 * t + 0.002 * np.sin(2 * np.pi * 5.1 * t)
    y = np.sin(ph) + 0.19 * np.sin(2 * ph + 0.15) + 0.045 * np.sin(3 * ph)
    breath = 0.985 + 0.015 * np.sin(2 * np.pi * 7.0 * t)
    return 0.42 * y * breath * adsr(n, a=0.045, d=0.08, s=0.9,
                                     r=min(0.13, dur / 3), fs=fs)


def pad_chord(midis, dur, fs=FS, fc=2200.0, attack=0.38, release=0.7):
    """Wide string pad: three detuned bowed voices per chord tone.
    Short `attack`/`release` keep a brief chord from smearing into the next."""
    n = int(dur * fs)
    y = np.zeros(n, dtype=np.float64)
    rng = np.random.default_rng(int(sum(midis)) if len(midis) else 0)
    for m in midis:
        f0 = float(midi_to_hz(m))
        for c in (-5, 0, 5):
            y += saw(f0 * cents(c), n, fs, max_hz=6500.0,
                     rolloff=1.35, phase=rng.uniform(0, 6.28))
    y = _soft_filter(y, fc, fs, passes=2)
    y /= np.max(np.abs(y)) + 1e-12
    return 0.78 * y * adsr(n, a=attack, d=0.22, s=1.0,
                            r=min(release, dur / 3), fs=fs)


def bass_note(midi, dur, fs=FS):
    """Punchy bass: dark saw plus a sine fundamental and quick decay."""
    f0 = float(midi_to_hz(midi))
    n = int(dur * fs)
    t = np.arange(n) / fs
    y = 0.55 * saw(f0, n, fs, max_hz=1500.0, rolloff=1.25)
    y += 0.95 * np.sin(2 * np.pi * f0 * t)
    y = _soft_filter(y, 950.0, fs)
    return 0.68 * y * adsr(n, a=0.004, d=0.19, s=0.52,
                            r=min(0.09, dur / 3), fs=fs)


# ---------------------------------------------------------------------------
# Percussion
# ---------------------------------------------------------------------------

def guitar(midi, dur, fs=FS, mute=False, power=True, seed=0):
    """Distorted electric guitar: tuned plucked strings -> amp saturation -> cabinet

    `power` plays root + fifth + octave (a power chord) with `midi` the root;
    `mute` is a short, tight palm-muted chug. Each string is ECHO's sub-sample
    tuned Karplus-Strong pluck, so the distortion only adds harmonics: the
    chord stays in tune.
    """
    n = int(dur * fs)
    rng = np.random.default_rng(seed)
    tones = (midi, midi + 7, midi + 12) if power else (midi,)
    y = np.zeros(n)
    for k, m in enumerate(tones):
        y += (1.0 if k == 0 else 0.8) * dsp.pluck(
            float(midi_to_hz(m)), dur, fs, t60=0.35 if mute else 2.4,
            damping=0.35 if mute else 0.12, pick_position=0.2, rng=rng, release=0.02)
    y = dsp.soft_clip(y / (np.max(np.abs(y)) + 1e-9), 8.0 if not mute else 6.0)
    y = _soft_filter(y, 3300.0, fs, passes=2)                       # cabinet: roll off the fizz
    y = y - _soft_filter(y, 90.0, fs)                              # ...and the mud
    env = adsr(n, a=0.002, d=0.05, s=0.9, r=min(0.07, dur / 3), fs=fs)
    return 0.55 * y / (np.max(np.abs(y)) + 1e-9) * env


def choir(midi, dur, fs=FS, seed=0):
    """Choir "ah": a detuned saw ensemble shaped by vowel formants (800/1150/2800 Hz)"""
    f0 = float(midi_to_hz(midi))
    n = int(dur * fs)
    y = np.zeros(n)
    for k, c in enumerate((-7, -3, 0, 3, 7)):
        y += saw(f0 * cents(c), n, fs, max_hz=5000, rolloff=1.0,
                 vib_hz=4.9 + 0.13 * k, vib_depth=0.004, vib_delay=0.4, phase=1.3 * k)
    y += 0.05 * np.random.default_rng(seed).standard_normal(n)      # breath
    F = np.fft.rfftfreq(n, 1 / fs)

    def formant(fc, bw):
        return np.exp(-0.5 * (np.log2(np.maximum(F, 1.0) / fc) / bw) ** 2)

    H = formant(800, 0.22) + 0.55 * formant(1150, 0.2) + 0.18 * formant(2800, 0.25) + 0.03
    y = np.fft.irfft(np.fft.rfft(y) * H, n)
    y /= np.max(np.abs(y)) + 1e-12
    return 0.7 * y * adsr(n, a=0.35, d=0.2, s=0.9, r=min(0.6, dur / 3), fs=fs)


def spiccato(midi, dur, fs=FS):
    """Short bowed string: fast attack, quick decay. Ostinatos, runs, tremolo."""
    f0 = float(midi_to_hz(midi))
    n = int(dur * fs)
    y = 0.5 * saw(f0 * cents(-2), n, fs, max_hz=5500, rolloff=1.2)
    y += 0.5 * saw(f0 * cents(2), n, fs, max_hz=5500, rolloff=1.3)
    y = _soft_filter(y, min(3600.0, f0 * 7), fs)
    t = np.arange(n) / fs
    env = np.minimum(1.0, t / 0.006) * np.exp(-t / 0.13)
    env *= np.minimum(1.0, (n - 1 - np.arange(n)) / max(1, 0.01 * fs))
    return 0.8 * y * env


def _rest_hz(pitch, default):
    return default if pitch is None else float(midi_to_hz(pitch))


def _dull(y, fc, fs=FS):
    """Take the hiss off a noise percussion hit (white-ish noise reads as screech)"""
    y = _soft_filter(y, fc, fs, passes=2)
    return y / (np.max(np.abs(y)) + 1e-12)


def kick(fs=FS, pitch=None):
    """Kick drum; `pitch` (MIDI) is the note its body settles on (default ~46 Hz)"""
    n = int(0.36 * fs)
    t = np.arange(n) / fs
    f_end = _rest_hz(pitch, 46.0)
    freq = f_end * (1.0 + 2.5 * np.exp(-t / 0.034))
    phase = 2 * np.pi * np.cumsum(freq) / fs
    body = np.sin(phase) * np.exp(-t / 0.145)
    click = np.random.default_rng(1).uniform(-1, 1, n) * np.exp(-t / 0.002)
    return body + 0.22 * click


def snare(seed=0, fs=FS):
    n = int(0.31 * fs)
    t = np.arange(n) / fs
    noise = np.diff(np.random.default_rng(seed).uniform(-1, 1, n + 1))
    y = 0.72 * noise * np.exp(-t / 0.075)
    y += 0.55 * np.sin(2 * np.pi * 190 * t) * np.exp(-t / 0.052)
    return y / (np.max(np.abs(y)) + 1e-12)


def hat(open_=False, seed=0, fs=FS):
    n = int((0.42 if open_ else 0.085) * fs)
    t = np.arange(n) / fs
    noise = np.diff(np.random.default_rng(seed).uniform(-1, 1, n + 1))
    y = noise * np.exp(-t / (0.115 if open_ else 0.013))
    return y / (np.max(np.abs(y)) + 1e-12)


def crash(fs=FS):
    n = int(2.7 * fs)
    t = np.arange(n) / fs
    noise = np.diff(np.random.default_rng(99).uniform(-1, 1, n + 1))
    y = noise * np.exp(-t / 0.78)
    return y / (np.max(np.abs(y)) + 1e-12)


def tom(seed=0, fs=FS, pitch=None):
    """Short cinematic tom with a falling pitch and a little attack noise;
    `pitch` (MIDI) is the note it settles on (default ~125 Hz)."""
    n = int(0.34 * fs)
    t = np.arange(n) / fs
    f_end = _rest_hz(pitch, 125.0)
    freq = f_end * (1.0 + 0.68 * np.exp(-t / 0.055))
    phase = 2 * np.pi * np.cumsum(freq) / fs
    body = np.sin(phase) * np.exp(-t / 0.19)
    noise = np.random.default_rng(seed).uniform(-1, 1, n) * np.exp(-t / 0.006)
    y = body + 0.10 * noise
    return y / (np.max(np.abs(y)) + 1e-12)


def impact(seed=0, fs=FS, pitch=None):
    """Low orchestral impact: descending sine body plus a short noisy transient;
    `pitch` (MIDI) is the note the body settles on (default ~38 Hz)."""
    n = int(1.15 * fs)
    t = np.arange(n) / fs
    f_end = _rest_hz(pitch, 38.0)
    freq = f_end * (1.0 + 1.97 * np.exp(-t / 0.11))
    phase = 2 * np.pi * np.cumsum(freq) / fs
    body = np.sin(phase) * np.exp(-t / 0.48)
    noise = np.random.default_rng(seed).uniform(-1, 1, n) * np.exp(-t / 0.018)
    y = body + 0.16 * noise
    return y / (np.max(np.abs(y)) + 1e-12)


def drum_hit(kind, vel=1.0, seed=0, fs=FS, pitch=None):
    """One drum hit; levels are balanced for the synthesized kit.
    `pitch` (MIDI) tunes kick, tom and impact; other kinds ignore it."""
    if kind == "kick":
        return 1.0 * vel * kick(fs, pitch)
    if kind == "snare":
        return 0.72 * vel * snare(seed, fs)
    if kind == "hat":
        return 0.20 * vel * _dull(hat(False, seed, fs), 8500.0, fs)
    if kind == "open":
        return 0.24 * vel * _dull(hat(True, seed, fs), 8000.0, fs)
    if kind == "crash":
        return 0.40 * vel * _dull(crash(fs), 6500.0, fs)
    if kind == "tom":
        return 0.72 * vel * tom(seed, fs, pitch)
    if kind == "impact":
        return 0.75 * vel * impact(seed, fs, pitch)
    raise ValueError(f"unknown drum '{kind}'")


def riser(seconds, fs=FS, seed=3, f_lo=250.0, f_hi=9000.0):
    """White noise through a low-pass whose cutoff rises exponentially."""
    n = max(1, int(seconds * fs))
    noise = np.random.default_rng(seed).uniform(-1, 1, n)
    u = np.arange(n) / max(n - 1, 1)
    fc = f_lo * (f_hi / f_lo) ** u
    y = dsp.one_pole(noise, dsp.cutoff_to_alpha(fc, fs))
    y /= np.max(np.abs(y)) + 1e-12
    return y * u ** 1.7 * np.clip((1.0 - u) / 0.035, 0.0, 1.0)
