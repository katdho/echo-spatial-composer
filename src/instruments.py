"""instruments.py: the synthesized instruments used by composition.py.

Everything here is plain NumPy (no pyquist), so each function takes a frequency and a
length and returns a mono float array. composition.py wraps them in pq.Audio and renders
them through pq.Score.

  saw / lead / pad_chord   additive synthesis: sums of sine harmonics with a 1/h^k roll-off
                           (a band-limited sawtooth), with vibrato and detuned voices
  bass_note                sawtooth + sub sine with a quick decay
  kick, snare, hat, crash  drum synthesis from sine sweeps and noise
  riser                    white noise through a low-pass whose cutoff sweeps upward,
                           using echo.dsp.one_pole with a per-sample coefficient
"""

import numpy as np

from echo import dsp

FS = 44100


def midi_to_hz(m):
    return 440.0 * 2.0 ** ((np.asarray(m, dtype=np.float64) - 69.0) / 12.0)


def adsr(n, a=0.02, d=0.1, s=0.8, r=0.1, fs=FS):
    """Envelope n samples long; the release ends exactly at the last sample"""
    t = np.arange(n) / fs
    dur = n / fs
    r = max(1e-3, min(r, dur / 2))
    env = np.minimum(1.0, t / max(a, 1e-4))
    env = env * (1.0 - (1.0 - s) * np.clip((t - a) / max(d, 1e-4), 0.0, 1.0))
    return env * np.clip((dur - t) / r, 0.0, 1.0)


def saw(f0, n, fs=FS, max_hz=9000.0, rolloff=1.0, vib_hz=0.0, vib_depth=0.0, vib_delay=0.2, phase=0.0):
    """Band-limited sawtooth built by adding sine harmonics (amplitude 1/h**rolloff).

    Vibrato (frequency modulation of the phase) fades in after `vib_delay` seconds.
    `vib_depth` is the peak deviation as a fraction of f0 (0.01 = 17 cents).
    """
    t = np.arange(n) / fs
    ph = 2 * np.pi * f0 * t + phase
    if vib_depth > 0 and vib_hz > 0:
        ramp = np.clip((t - vib_delay) / 0.3, 0.0, 1.0)
        beta = vib_depth * f0 / vib_hz                       # modulation index in radians
        ph = ph + beta * ramp * (1.0 - np.cos(2 * np.pi * vib_hz * t))
    nh = int(np.clip(max_hz // f0, 1, 40))
    y = np.zeros(n)
    for h in range(1, nh + 1):
        y += np.sin(h * ph) / h ** rolloff
    return y / (np.max(np.abs(y)) + 1e-12)


def cents(c):
    return 2.0 ** (c / 1200.0)


def lead(midi, dur, fs=FS):
    """Brassy lead: two slightly detuned saws with vibrato and a gentle attack"""
    f0 = float(midi_to_hz(midi))
    n = int(dur * fs)
    y = saw(f0 * cents(-6), n, fs, rolloff=0.9, vib_hz=5.5, vib_depth=0.007, phase=0.0)
    y += saw(f0 * cents(+6), n, fs, rolloff=0.9, vib_hz=5.6, vib_depth=0.007, phase=1.3)
    return 0.5 * y * adsr(n, a=0.03, d=0.15, s=0.8, r=min(0.2, dur / 3), fs=fs)


def pad_chord(midis, dur, fs=FS, fc=2200.0):
    """String pad: each chord tone is three detuned saws, softened with a low-pass"""
    n = int(dur * fs)
    y = np.zeros(n)
    rng = np.random.default_rng(int(sum(midis)))
    for m in midis:
        f0 = float(midi_to_hz(m))
        for c in (-9, 0, 9):
            y += saw(f0 * cents(c), n, fs, max_hz=6000.0, rolloff=1.3, phase=rng.uniform(0, 6.28))
    y = dsp.one_pole(y, dsp.cutoff_to_alpha(fc, fs))
    y = dsp.one_pole(y, dsp.cutoff_to_alpha(fc, fs))
    y /= np.max(np.abs(y)) + 1e-12
    return 0.8 * y * adsr(n, a=0.35, d=0.2, s=1.0, r=0.6, fs=fs)


def bass_note(midi, dur, fs=FS):
    """Punchy bass: a saw (kept dark) plus a sine at the same pitch"""
    f0 = float(midi_to_hz(midi))
    n = int(dur * fs)
    y = 0.6 * saw(f0, n, fs, max_hz=1400.0, rolloff=1.2) + 0.9 * np.sin(2 * np.pi * f0 * np.arange(n) / fs)
    y = dsp.one_pole(y, dsp.cutoff_to_alpha(900.0, fs))
    return 0.7 * y * adsr(n, a=0.005, d=0.2, s=0.55, r=min(0.08, dur / 3), fs=fs)


# ---------------------------------------------------------------- drums
def kick(fs=FS):
    n = int(0.35 * fs)
    t = np.arange(n) / fs
    freq = 48.0 + 110.0 * np.exp(-t / 0.035)               # pitch drops from ~160 Hz to 48 Hz
    y = np.sin(2 * np.pi * np.cumsum(freq) / fs) * np.exp(-t / 0.13)
    click = np.random.default_rng(1).uniform(-1, 1, n) * np.exp(-t / 0.002)
    return y + 0.25 * click


def snare(seed=0, fs=FS):
    n = int(0.3 * fs)
    t = np.arange(n) / fs
    noise = np.diff(np.random.default_rng(seed).uniform(-1, 1, n + 1))     # difference = high-pass
    y = 0.7 * noise * np.exp(-t / 0.07) + 0.6 * np.sin(2 * np.pi * 190 * t) * np.exp(-t / 0.05)
    return y / (np.max(np.abs(y)) + 1e-12)


def hat(open_=False, seed=0, fs=FS):
    n = int((0.4 if open_ else 0.08) * fs)
    t = np.arange(n) / fs
    noise = np.diff(np.random.default_rng(seed).uniform(-1, 1, n + 1))
    y = noise * np.exp(-t / (0.1 if open_ else 0.012))
    return y / (np.max(np.abs(y)) + 1e-12)


def crash(fs=FS):
    n = int(2.5 * fs)
    t = np.arange(n) / fs
    noise = np.diff(np.random.default_rng(99).uniform(-1, 1, n + 1))
    y = noise * np.exp(-t / 0.7)
    return y / (np.max(np.abs(y)) + 1e-12)


def drum_hit(kind, vel=1.0, seed=0, fs=FS):
    """One drum hit; peak level is set per drum so the kit sits together"""
    if kind == "kick":
        return 1.0 * vel * kick(fs)
    if kind == "snare":
        return 0.75 * vel * snare(seed, fs)
    if kind == "hat":
        return 0.28 * vel * hat(False, seed, fs)
    if kind == "open":
        return 0.3 * vel * hat(True, seed, fs)
    if kind == "crash":
        return 0.45 * vel * crash(fs)
    raise ValueError(f"unknown drum '{kind}'")


# ---------------------------------------------------------------- riser
def riser(seconds, fs=FS, seed=3, f_lo=250.0, f_hi=9000.0):
    """White noise whose low-pass cutoff sweeps up exponentially while it gets louder"""
    n = int(seconds * fs)
    noise = np.random.default_rng(seed).uniform(-1, 1, n)
    u = np.arange(n) / n
    fc = f_lo * (f_hi / f_lo) ** u
    y = dsp.one_pole(noise, dsp.cutoff_to_alpha(fc, fs))
    y /= np.max(np.abs(y)) + 1e-12
    return y * u ** 2 * np.clip((1.0 - u) / 0.04, 0.0, 1.0)