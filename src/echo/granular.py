"""granular.py: granular synthesis for ECHO.

Turns any recording (or generated sound) into an evolving texture by scattering
many short, windowed "grains" cut from the source and overlap-adding them.

    from echo.granular import grain_cloud
    texture = grain_cloud("my_recording.wav", seconds=20, grain_ms=60, density=40,
                          position=Curve([(0, 0.1), (20, 0.9)]), pitch_spread=2.0)
    e.add_source(texture, "cloud", motion=Orbit(radius=5, speed=0.05))

Two layers:
  granulate()    pure NumPy: mono array in, mono array out
  grain_cloud()  convenience wrapper: accepts a file path / pq.Audio / array and
                 returns a mono pq.Audio that ECHO's add_source() accepts

Parameters that can change over time (grain_ms, density, position, rate) accept
either a number or a function of time in seconds. echo.Curve works directly:
    density=Curve([(0, 5), (10, 80)], "smoothstep")

How it works, per grain:
  1. Pick an onset time (regular, or random "Poisson" scatter).
  2. Pick a spot in the source (position +/- jitter) and a playback ratio
     (rate, plus a random pitch offset in semitones).
  3. Read grain_ms of output by resampling the source around that spot with
     linear interpolation (reading faster => higher pitch).
  4. Multiply by a Hann window so the grain fades in/out and never clicks.
  5. Add it into the output at its onset (overlap-add).
Output level is divided by sqrt(grains overlapping at once) so changing density
changes the texture, not the loudness.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

F_S = 44100


def _as_fn(v):
    """Wrap a constant as a function of time; leave callables alone"""
    if callable(v):
        return lambda t: float(np.asarray(v(t)))
    c = float(v)
    return lambda t: c


def granulate(x, seconds: float, fs: int = F_S, grain_ms=80.0, density=20.0,
              position=0.5, position_jitter: float = 0.02, rate=1.0,
              pitch_spread: float = 0.0, pitches=None, reverse_prob: float = 0.0,
              scatter: str = "poisson", seed: int = 0) -> np.ndarray:
    """Granulate the mono signal `x` into `seconds` of output (mono float32)

    grain_ms        grain length in ms (typical 10-300)           [number or f(t)]
    density         grains per second (typical 2-200)             [number or f(t)]
    position        where in the source grains are read, 0..1      [number or f(t)]
    position_jitter random scatter of position, as a fraction of the source (0..1)
    rate            playback ratio of each grain (1 = original, 2 = octave up,
                    negative = backwards)                          [number or f(t)]
    pitch_spread    each grain gets a random pitch offset of +/- this many semitones
                    (small values, e.g. 0.1, make a gentle shimmer; large ones sound out of tune)
    pitches         optional list of semitone offsets; each grain picks one at random, so the
                    cloud only plays notes you choose, e.g. [-12, 0, 0, 7, 12] (repeat a value
                    to make it more likely)
    reverse_prob    chance (0..1) that a grain plays backwards
    scatter         "regular" = evenly spaced onsets, "poisson" = random onsets
    seed            makes the random choices repeatable
    """
    x = np.asarray(x, dtype=np.float64).reshape(-1)
    n_src = len(x)
    if n_src < 2:
        raise ValueError("source is too short to granulate")
    if seconds <= 0:
        raise ValueError("seconds must be positive")
    if scatter not in ("regular", "poisson"):
        raise ValueError("scatter must be 'regular' or 'poisson'")

    grain_s = _as_fn(grain_ms)
    dens = _as_fn(density)
    pos = _as_fn(position)
    rate_f = _as_fn(rate)
    rng = np.random.default_rng(seed)

    max_grain = int(0.5 * fs)                       # safety cap: 500 ms
    out = np.zeros(int(seconds * fs) + max_grain + 1)

    t = 0.0
    while t < seconds:
        d = max(dens(t), 0.1)                       # grains per second
        L = int(np.clip(grain_s(t) * 1e-3 * fs, 8, max_grain))

        # playback ratio: rate * random pitch offset, sometimes reversed
        ratio = rate_f(t) * 2.0 ** (rng.uniform(-pitch_spread, pitch_spread) / 12.0)
        if pitches is not None and len(pitches):
            ratio *= 2.0 ** (rng.choice(pitches) / 12.0)
        if rng.random() < reverse_prob:
            ratio = -ratio
        if abs(ratio) < 1e-3:
            ratio = 1e-3

        # centre the grain on the chosen source position
        centre = (pos(t) + rng.uniform(-position_jitter, position_jitter)) * (n_src - 1)
        start = centre - 0.5 * L * ratio
        idx = start + np.arange(L) * ratio
        idx = np.mod(idx, n_src - 1)                # wrap round the source, never out of range
        i0 = idx.astype(np.int64)
        frac = idx - i0
        grain = x[i0] * (1.0 - frac) + x[i0 + 1] * frac

        # Hann window: the grain fades in and out
        grain *= 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(L) / L)

        # keep loudness steady as density/grain size change
        overlap = max(1.0, d * L / fs)
        grain /= np.sqrt(overlap)

        n0 = int(t * fs)
        out[n0:n0 + L] += grain

        t += (1.0 / d) if scatter == "regular" else rng.exponential(1.0 / d)

    return out[:int(seconds * fs)].astype(np.float32)


def grain_cloud(source, seconds: float, fs: int = F_S, **kw):
    """Granulate a file path, pq.Audio or NumPy array; returns a mono pq.Audio

    Accepts the same keyword arguments as granulate()
    """
    import pyquist as pq                            # imported here so granulate() has no pyquist dependency

    if isinstance(source, (str, Path)):
        source = pq.Audio.from_file(str(source))
    if isinstance(source, pq.Audio):
        a = source.as_mono()
        if a.sample_rate != fs:
            a = a.resample(fs)
        x = np.asarray(a.samples[:, 0], dtype=np.float64)
    else:
        x = np.asarray(source, dtype=np.float64).reshape(-1)
    y = granulate(x, seconds, fs=fs, **kw)
    return pq.Audio(y, fs)