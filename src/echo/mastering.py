"""mastering.py: final-mix polish for a rendered ECHO scene.

    from echo import mastering
    audio = mastering.master(scene.render(seconds))
"""

from __future__ import annotations
import numpy as np
import pyquist as pq
from . import dsp


def master(audio: pq.Audio, drive: float = 2.0, lowpass_hz: float = 12000.0,
           fade_in: float = 0.05, fade_out: float = 3.0,
           peak_dbfs: float = -1.0) -> pq.Audio:
    """Soft-clip, gently low-pass, fade the ends, and normalize to `peak_dbfs`"""
    fs = audio.sample_rate
    y = np.asarray(audio.samples, dtype=np.float64)
    y = y / (np.max(np.abs(y)) + 1e-12)
    y = dsp.soft_clip(y, drive)
    alpha = dsp.cutoff_to_alpha(lowpass_hz, fs)
    for ch in range(y.shape[1]):
        for _ in range(2):
            y[:, ch] = dsp.one_pole(y[:, ch], alpha)
    n_in = min(int(fade_in*fs), len(y))
    n_out = min(int(fade_out*fs), len(y))
    if n_in:
        y[:n_in] *= np.linspace(0, 1, n_in)[:, None]
    if n_out:
        y[-n_out:] *= np.linspace(1, 0, n_out)[:, None]
    return pq.Audio(y.astype(np.float32), fs).normalize(peak_dbfs=peak_dbfs, in_place=False)
