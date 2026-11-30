"""theory.py: chords, keys, and chord-aware harmony.

Parts that are written note by note drift out of tune with each other when
each one picks pitches on its own. This module keeps every part honest: a
`Timeline` says which chord (and key) is sounding at any moment, a `Chord`
knows its own tones, and `harmonize` / `Chord.nearest` choose pitches that
are chord tones by construction. `audit` then checks finished parts.

    tl = Timeline()
    tl.add(0.0, 1.6, Chord(9, minor=True), Key(9, minor=True))   # Am in A minor
    chord = tl.at(0.4)
    chord.nearest(76)           # nearest chord tone to E5 -> 76
    harmonize(72, chord)        # a chord tone a third/sixth from C5 -> 76 (E5)
"""

from __future__ import annotations
from bisect import bisect_right
from dataclasses import dataclass

NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
NATURAL_MINOR = (0, 2, 3, 5, 7, 8, 10)
MAJOR = (0, 2, 4, 5, 7, 9, 11)


@dataclass(frozen=True)
class Chord:
    """A major or minor triad: `root` is a pitch class (0 = C ... 11 = B)"""
    root: int
    minor: bool = False

    @property
    def third(self) -> int:
        return 3 if self.minor else 4

    @property
    def pcs(self) -> tuple:
        r = self.root % 12
        return (r, (r + self.third) % 12, (r + 7) % 12)

    @property
    def name(self) -> str:
        return NOTE_NAMES[self.root % 12] + ("m" if self.minor else "")

    def transposed(self, semitones: int) -> "Chord":
        return Chord((self.root + semitones) % 12, self.minor)

    def contains(self, midi) -> bool:
        return int(round(midi)) % 12 in self.pcs

    def tones(self, lo: int, hi: int) -> list:
        """Every chord tone (MIDI) from `lo` to `hi` inclusive, ascending"""
        return [m for m in range(int(lo), int(hi) + 1) if m % 12 in self.pcs]

    def voice(self, low: int) -> list:
        """Root-position voicing [root, third, fifth, octave] with the root
        in the octave starting at MIDI `low`"""
        root = low + ((self.root - low) % 12)
        return [root, root + self.third, root + 7, root + 12]

    def bass_root(self, low: int = 40) -> int:
        return low + ((self.root - low) % 12)

    def nearest(self, midi, lo: int | None = None, hi: int | None = None) -> int:
        """The chord tone closest to `midi` (ties go up), within [lo, hi] if given"""
        lo = int(midi) - 12 if lo is None else lo
        hi = int(midi) + 12 if hi is None else hi
        pool = self.tones(lo, hi)
        if not pool:
            raise ValueError(f"no {self.name} tone between {lo} and {hi}")
        return min(pool, key=lambda m: (abs(m - midi), -m))


@dataclass(frozen=True)
class Key:
    tonic: int
    minor: bool = True

    @property
    def scale_pcs(self) -> tuple:
        steps = NATURAL_MINOR if self.minor else MAJOR
        return tuple((self.tonic + s) % 12 for s in steps)

    def transposed(self, semitones: int) -> "Key":
        return Key((self.tonic + semitones) % 12, self.minor)

    def contains(self, midi) -> bool:
        return int(round(midi)) % 12 in self.scale_pcs


class Timeline:
    """Which chord and key sound at each moment: contiguous [t0, t1) segments"""

    def __init__(self):
        self._t0, self._t1, self._chord, self._key = [], [], [], []

    def add(self, t0: float, t1: float, chord: Chord, key: Key):
        if t1 <= t0:
            raise ValueError("segment must have positive length")
        if self._t1 and t0 < self._t1[-1] - 1e-9:
            raise ValueError("segments must be added in time order, without overlap")
        self._t0.append(t0); self._t1.append(t1)
        self._chord.append(chord); self._key.append(key)

    def _i(self, t: float) -> int:
        i = bisect_right(self._t0, t + 1e-9) - 1
        if i < 0 or t > self._t1[-1] + 1e-9:
            raise ValueError(f"no chord at t={t:.3f}s")
        return min(i, len(self._t0) - 1)

    def at(self, t: float) -> Chord:
        return self._chord[self._i(t)]

    def key_at(self, t: float) -> Key:
        return self._key[self._i(t)]

    def start_of(self, t: float) -> float:
        """When the chord sounding at `t` began"""
        return self._t0[self._i(t)]

    def end_of(self, t: float) -> float:
        """When the chord sounding at `t` changes (or the timeline ends)"""
        return self._t1[self._i(t)]

    def clip(self, t: float, dur: float, ring: float = 0.0) -> float:
        """Shorten `dur` so a note started at `t` stops at the chord change
        (plus `ring` seconds of legato overlap)"""
        return max(0.0, min(dur, self.end_of(t) - t + ring))

    def segments(self):
        return list(zip(self._t0, self._t1, self._chord, self._key))


# Preference order: thirds/sixths above, then below, then fourths.
HARMONY_INTERVALS = (3, 4, 8, 9, -3, -4, -8, -9, 5, -5)


def harmonize(midi: int, chord: Chord, lo: int = 55, hi: int = 96,
              intervals=HARMONY_INTERVALS):
    """A consonant companion to melody note `midi`, always a tone of `chord`

    Tries a third or sixth above, then below, then a fourth, and returns the
    first that is a chord tone inside [lo, hi]. Returns None when nothing
    fits, so the caller simply leaves that note unharmonized.
    """
    for iv in intervals:
        cand = int(midi) + iv
        if lo <= cand <= hi and chord.contains(cand):
            return cand
    return None


def seventh_pc(chord: Chord, key: Key):
    """Pitch class of the key's own 7th above `chord`'s root (m7 or maj7), or None"""
    for iv in (10, 11):
        pc = (chord.root + iv) % 12
        if pc in key.scale_pcs:
            return pc
    return None


def scale_run(start: int, n: int, key: Key, chord: Chord | None = None,
              up: bool = True) -> list:
    """`n` stepwise notes from `start` through the key's scale (plus the chord's
    own tones, so a dominant's raised leading tone is allowed)"""
    pcs = set(key.scale_pcs) | (set(chord.pcs) if chord else set())
    out, m = [int(start)], int(start)
    while len(out) < n:
        m += 1 if up else -1
        while m % 12 not in pcs:
            m += 1 if up else -1
        out.append(m)
    return out


def voice_lead(prev, chord: Chord, lo: int = 55, hi: int = 72) -> list:
    """A triad of `chord` in [lo, hi] that moves as little as possible from `prev`

    `prev` is the previous voicing (or None). Every chord tone is present, so
    pads and horns glide between chords instead of jumping to root position.
    """
    pools = [[m for m in range(lo, hi + 1) if m % 12 == pc] for pc in chord.pcs]
    best, best_cost = None, 1e9
    for a in pools[0]:
        for b in pools[1]:
            for c in pools[2]:
                v = sorted((a, b, c))
                spread = v[2] - v[0]
                if prev is None:
                    cost = spread + 0.1 * abs(v[1] - (lo + hi) / 2)
                else:
                    pv = sorted(prev)[:3]
                    cost = sum(abs(x - y) for x, y in zip(v, pv)) + 0.3 * spread
                if cost < best_cost:
                    best, best_cost = v, cost
    return best


def harmonize_line(notes, timeline: Timeline, lo: int = 52, hi: int = 80):
    """Harmony for a whole melodic phrase: [(onset, midi), ...] -> [midi | None, ...]

    Each harmony note is a chord tone a third, sixth (or, less often, fourth)
    from the melody. A Viterbi search picks the line that
      - stays mostly below the melody and out of the shrill register,
      - moves by small steps instead of jumping to a new interval each note,
      - avoids parallel fifths and octaves with the melody.
    A note with no consonant chord tone is left out (None) and the line restarts.
    """
    ivs = (-3, -4, -8, -9, 3, 4, 8, 9, -5, 5)

    def base(iv, c):
        cost = 0.0 if abs(iv) in (3, 4, 8, 9) else 2.5
        cost += 0.8 if iv > 0 else 0.0
        return cost + 0.4 * max(0, c - 72)

    cands = []
    for t, m in notes:
        ch = timeline.at(t)
        cands.append([(m + iv, iv) for iv in ivs
                      if lo <= m + iv <= hi and ch.contains(m + iv)])

    out = [None] * len(notes)
    i = 0
    while i < len(notes):
        if not cands[i]:
            i += 1
            continue
        j = i
        while j < len(notes) and cands[j]:
            j += 1
        # Viterbi over notes i..j-1
        cost = [[base(iv, c) for c, iv in cands[i]]]
        back = []
        for k in range(i + 1, j):
            row, brow = [], []
            for c1, iv1 in cands[k]:
                best, arg = 1e9, 0
                for n, (c0, iv0) in enumerate(cands[k - 1]):
                    step = cost[-1][n] + 0.5 * abs(c1 - c0) + 0.15 * abs(abs(iv1) - abs(iv0))
                    ic0, ic1 = (-iv0) % 12, (-iv1) % 12
                    if ic0 == ic1 and ic0 in (0, 7) and notes[k][1] != notes[k - 1][1]:
                        step += 8.0           # parallel fifths / octaves
                    if step < best:
                        best, arg = step, n
                row.append(best + base(iv1, c1))
                brow.append(arg)
            cost.append(row)
            back.append(brow)
        n = min(range(len(cost[-1])), key=lambda x: cost[-1][x])
        for k in range(j - 1, i - 1, -1):
            out[k] = cands[k][n][0]
            if k > i:
                n = back[k - i - 1][n]
        i = j
    return out


def audit(notes, timeline: Timeline, mode: str = "chord", ring: float = 0.12,
          extra=None):
    """Check (onset_s, dur_s, midi) notes against a `Timeline`; returns problems

    mode="chord": every note must be a tone of the chord sounding at its onset,
                  and of any later chord it still sounds in after `ring` seconds
    extra:        optional f(t) -> set of additional allowed pitch classes at time t
                  (e.g. the 7th of the chord, for parts that voice 7th chords)
    mode="key":   pitch class must be in the key's scale or in the current chord
                  (for a melody: passing notes are fine, chromatic wrong notes
                  are not)
    """
    problems = []
    for t, dur, midi in notes:
        chord, key = timeline.at(t), timeline.key_at(t)
        if mode == "key":
            if not (key.contains(midi) or chord.contains(midi)):
                problems.append((t, midi, f"outside key and {chord.name}"))
            continue
        allowed = extra(t) if extra else ()
        if not (chord.contains(midi) or int(midi) % 12 in allowed):
            problems.append((t, midi, f"not in {chord.name}"))
            continue
        end = t + dur
        while timeline.end_of(t) + ring < end - 1e-9:
            t = timeline.end_of(t) + 1e-6
            later = timeline.at(t)
            if not (later.contains(midi) or int(midi) % 12 in (extra(t) if extra else ())):
                problems.append((t, midi, f"rings into {later.name}"))
                break
    return problems
