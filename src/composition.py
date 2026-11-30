"""Cinematic fantasy/anime-inspired composition rendered through ECHO.

Run from this directory:
    python composition.py
    python composition.py --source my_sound.wav
    python composition.py --out my_mix.wav

46 bars at 150 BPM (73.6 seconds plus a ring-out and reverb tail), moving from
A minor to B minor.  The arrangement uses independent string, brass, flute,
harp, bass, and percussion parts rather than a single lead over a pad.

Everything that is pitched is derived from one chord Timeline (echo.theory), so
the violin harmony, flute countermelody, horns, cello, harp, bass, pad, bridge
cloud and tuned percussion all play tones of the chord that is sounding.
`python composition.py` audits every part against that timeline before rendering.
"""

import argparse
from pathlib import Path

import numpy as np
import pyquist as pq

from echo import (Chord, Curve, DelaySettings, Echo, Flyby, Key, Orbit, PolarPath,
                  Propagation, ReverbSettings, Room, Static, Timeline, grain_cloud,
                  harmonize_line, instruments as ins, mastering, sources, theory,
                  voice_lead)
from echo import dsp

HERE = Path(__file__).parent
FS = 44100
BPM = 150
BEAT = 60.0 / BPM
BAR = 4 * BEAT
N_BARS = 46
RING_OUT = 0.8          # extra seconds the final chord keeps sounding

# Chords are written in A minor and transposed by each section's `shift`.
CHORDS = {
    "Am": Chord(9, minor=True), "F": Chord(5), "C": Chord(0),
    "G": Chord(7), "E": Chord(4), "Dm": Chord(2, minor=True),
}
KEY = Key(9, minor=True)
# A bar is a chord name, or [(chord, beats), ...] when the chord changes mid-bar.
PROG = {
    "intro": ["Am", "F", "C", "G"],
    "verse": ["Am", "Am", "F", "F", "C", "G", "Am", "E"],
    "chorus": ["F", "G", "Am", "C", "F", "G", "Am", "E"],
    "bridge": ["F", "G", "F", "E"],
    # i - VI - iv - V - i in B minor. The last entry is one chord held for two
    # bars: the finale, a full-orchestra hit on the downbeat that is allowed to ring.
    "outro": ["Am", "F", "Dm", "E", [("Am", 8)]],
}
SECTIONS = [
    ("intro", 0, 0), ("verse", 4, 0), ("chorus", 12, 0),
    ("bridge", 20, 0), ("chorus", 24, 2), ("chorus", 32, 2),
    ("outro", 40, 2),
]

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
    # Closing phrase (A-minor reference, +2 in the outro): it climbs, leans on the
    # leading tone G# over the dominant, and resolves to a long held tonic.
    "outro": [
        (0, 81, 1.5), (1.5, 79, .5), (2, 76, 1), (3, 81, 1),
        (4, 77, 1.5), (5.5, 76, .5), (6, 74, 1), (7, 77, 1),
        (8, 77, 1.5), (9.5, 74, .5), (10, 77, 1), (11, 81, 1),
        (12, 76, 1), (13, 80, 1), (14, 83, 1), (15, 80, 1),
        (16, 81, 8)
    ],
}

ARP_8 = [0, 1, 2, 3, 2, 1, 2, 1]
ARP_16 = [0, 1, 2, 3, 2, 1, 2, 3, 0, 1, 2, 3, 2, 1, 2, 1]
TONIC_LOW = 33          # A1; the key's tonic for kick and impact (+shift)


def build_timeline():
    """One Chord + Key per stretch of time, shared by every part"""
    tl = Timeline()
    for name, first, shift in SECTIONS:
        key = KEY.transposed(shift)
        for i, entry in enumerate(PROG[name]):
            t = (first + i) * BAR
            segs = [(entry, 4)] if isinstance(entry, str) else entry
            for k, (chord_name, beats) in enumerate(segs):
                t1 = t + beats * BEAT
                if name == "outro" and i == len(PROG[name]) - 1 and k == len(segs) - 1:
                    t1 += RING_OUT          # the final chord rings out
                tl.add(t, t1, CHORDS[chord_name].transposed(shift), key)
                t = t1
    return tl


def tone_run(chord, n, low=45, high=69):
    """The first n chord tones from `low` upward: a tuned tom run"""
    return chord.tones(low, high)[:n]


GUITAR_RIFF = [(0, "power", 0.75), (0.75, "mute", 0.25), (1, "mute", 0.5), (1.5, "mute", 0.5),
               (2, "power", 0.75), (2.75, "mute", 0.25), (3, "mute", 0.5), (3.5, "power", 0.5)]
KICKS = {1: (0, 1.5, 2, 3.5),
         2: (0, 0.75, 1.5, 2, 2.75, 3.5),
         3: (0, 0.25, 0.75, 1.5, 2, 2.25, 2.75, 3.5, 3.75)}     # chorus 3: double kick
STABS = {1: ((0, 1.0), (2, 1.0)),
         2: ((0, 0.9), (1.5, 0.5), (2.5, 0.5)),
         3: ((0, 0.9), (1.5, 0.5), (2.5, 0.5), (3.5, 0.4))}     # syncopated brass hits
CHORUS_LEVEL = {12: 1, 24: 2, 32: 3}


def _above(pc, top, max_gap=6):
    """The pitch with class `pc` just above `top`, or None if it is far away"""
    m = top + 1
    while m % 12 != pc:
        m += 1
    return m if m - top <= max_gap else None


def build_events(tl=None):
    tl = tl or build_timeline()
    names = ("lead", "lead2", "harmony", "flute", "horns", "cello", "pad", "bass",
             "drums", "arp_a", "guitar", "choir", "ostinato", "trem")
    ev = {name: [] for name in names}
    ev["sev"] = {}                               # chord-segment start -> its 7th (pitch class)
    snare_seed = 0
    voicing = {"pad": None, "horns": None, "choir": None}   # voice leading across chords
    HOLD = 2 * BAR                               # the finale chord lasts two bars

    def put(part, t, midi, dur, ring=0.0, **kw):
        """Add a note, cut at the chord change so it never sounds over another chord"""
        d = tl.clip(t, dur, ring)
        if d > 0.02:
            ev[part].append((t, dict(midi=int(midi), dur=d, **kw)))

    def put_pluck(part, t, midi, dur):
        d = tl.clip(t, dur, 0.10)               # a harp rings ~0.1 s into the next chord
        if d > 0.02:
            ev[part].append((t, int(midi), d))

    def add_drum(t, kind, vel=1.0, seed=0, pitch=None):
        ev["drums"].append((t, dict(kind=kind, vel=vel, seed=seed, pitch=pitch)))

    def fill(t0, nbeats=4):
        nonlocal snare_seed
        steps = max(2, int(nbeats * 4))
        for k in range(steps):
            add_drum(t0 + k * BEAT / 4, "snare",
                     0.22 + 0.78 * k / (steps - 1), snare_seed)
            snare_seed += 1

    def seventh_for(s0, s1, chord, key):
        """The key's 7th over this chord, unless a melodic part is a semitone away from it"""
        pc = theory.seventh_pc(chord, key)
        if pc is None:
            return None
        for part in ("lead", "harmony", "flute"):
            for t, kw in ev[part]:
                if s0 - 1e-6 <= t < s1 - 1e-6 and (kw["midi"] - pc) % 12 in (1, 11):
                    return None
        return pc

    for name, first, shift in SECTIONS:
        prog = PROG[name]
        big = name == "chorus"
        lvl = CHORUS_LEVEL.get(first, 0)
        third_chorus = first == 32
        t_sec = first * BAR
        tonic = TONIC_LOW + shift
        phrase = []                              # (onset, midi, dur) for the harmony line

        # Main melody, with chord-aware companions.
        for b, midi, beats in MEL.get(name, []):
            t = t_sec + b * BEAT
            dur = beats * BEAT * (0.96 if name != "outro" else 0.94)
            pitch = midi + shift
            ev["lead"].append((t, dict(midi=pitch, dur=dur)))
            if name in ("verse", "chorus", "outro") and beats >= (1.0 if name == "verse" else 0.75):
                phrase.append((t, pitch, dur))
            if third_chorus:                     # a horn doubles the melody an octave below
                ev["lead2"].append((t, dict(midi=pitch - 12, dur=dur * 0.94)))

            # Flute answers in the gaps with a tone of the chord sounding then.
            if name == "chorus" and (int(b * 2) % 4 in (2, 3)):
                tf = t + 0.38 * BEAT
                target = pitch + (12 if not third_chorus else 7)
                put("flute", tf, tl.at(tf).nearest(target, 70, 86),
                    min(0.48 * BEAT, max(0.2, dur * 0.42)))

        # Voice-led harmony line (violins): thirds/sixths below the melody where possible.
        if phrase:
            line = harmonize_line([(t, m) for t, m, _ in phrase], tl)
            for (t, m, dur), h in zip(phrase, line):
                if h is not None:
                    put("harmony", t, h, dur * 0.92)

        for i in range(len(prog)):
            bar = first + i
            t0 = bar * BAR
            final_hit = name == "outro" and i == len(prog) - 1
            segs = [s for s in tl.segments() if t0 - 1e-6 <= s[0] < t0 + BAR - 1e-6]

            # String pad and choir: voice-led triads, with the key's 7th on top when it is
            # safe (never a semitone from the melody), so the chords are not bare triads.
            for s0, s1, chord, key in segs:
                sev = None if final_hit else seventh_for(s0, s1, chord, key)
                if sev is not None:
                    ev["sev"][s0] = sev
                tri = voice_lead(voicing["pad"], chord, 55, 70)
                voicing["pad"] = tri
                top = _above(sev, tri[-1]) if sev is not None else None
                ev["pad"].append((s0, dict(
                    midis=tri + ([top] if top else [tri[0] + 12]),
                    dur=HOLD + 0.6 if final_hit else (s1 - s0) + 0.15,
                    attack=0.10 if (s1 - s0) < 2 * BEAT else 0.38,
                    release=0.9 if final_hit else 0.3)))
                if first >= 24 and name in ("chorus", "outro"):
                    tc = voice_lead(voicing["choir"], chord, 57, 70)
                    voicing["choir"] = tc
                    topc = _above(sev, tc[-1]) if sev is not None else None
                    for m in tc + ([topc] if topc else []):
                        ev["choir"].append((s0, dict(
                            midi=m, dur=HOLD + 0.6 if final_hit else (s1 - s0) + 0.15)))

            # Bass, low strings and the guitar riff.
            if name == "verse":
                for q in range(4):
                    t = t0 + q * BEAT
                    put("bass", t, tl.at(t).bass_root(), BEAT * 0.88)
                for k in range(8):               # quiet palm-muted chug
                    t = t0 + k * BEAT / 2
                    put("guitar", t, tl.at(t).bass_root(), BEAT * 0.42, mute=True, power=False)
            elif big:
                for k, off in enumerate((0, 0, 12, 0, 0, 0, 12, 0)):
                    t = t0 + k * BEAT / 2
                    put("bass", t, tl.at(t).bass_root() + off, BEAT * 0.43)
                for k, off in enumerate((0, 7, 12, 7, 0, 7, 12, 7)):
                    t = t0 + k * BEAT / 2
                    put("cello", t, tl.at(t).bass_root() + off, BEAT * 0.43)
                for beat, kind, beats in GUITAR_RIFF:
                    t = t0 + beat * BEAT
                    put("guitar", t, tl.at(t).bass_root(), beats * BEAT * 0.95,
                        mute=kind == "mute", power=kind == "power")
                if lvl >= 2:                     # driving 16th-note string ostinato
                    for k, idx in enumerate([0, 2, 1, 2] * 4):
                        t = t0 + k * BEAT / 4
                        put("ostinato", t, tl.at(t).voice(55)[idx], BEAT / 4 * 0.95)
            elif name == "bridge":
                for s0, s1, chord, key in segs:
                    put("bass", s0, chord.bass_root(), (s1 - s0) * 0.96)
                    put("cello", s0, chord.bass_root() + 12, (s1 - s0) * 0.92)
                for k in range(16):              # tremolo strings, crescendo via gain curve
                    t = t0 + k * BEAT / 4
                    put("trem", t, tl.at(t).voice(60)[1 + k % 2], BEAT / 4 * 0.95)
            elif name == "outro":
                if final_hit:
                    chord = segs[0][2]
                    put("bass", t0, chord.bass_root(), HOLD + 0.4)
                    put("cello", t0, chord.bass_root() + 12, HOLD + 0.5)
                    put("guitar", t0, chord.bass_root(), HOLD + 0.3, mute=False, power=True)
                else:
                    for s0, s1, chord, _ in segs:
                        put("bass", s0, chord.bass_root(), (s1 - s0) * 0.88)
                    for q, off in enumerate((0, 7, 12, 7)):
                        t = t0 + q * BEAT
                        put("cello", t, tl.at(t).bass_root() + off, BEAT * 0.88)
                    for beat, kind, beats in GUITAR_RIFF:
                        t = t0 + beat * BEAT
                        put("guitar", t, tl.at(t).bass_root(), beats * BEAT * 0.95,
                            mute=kind == "mute", power=kind == "power")
                    if i >= 2:
                        for k, idx in enumerate([0, 2, 1, 2] * 4):
                            t = t0 + k * BEAT / 4
                            put("ostinato", t, tl.at(t).voice(55)[idx], BEAT / 4 * 0.95)

            # Brass: voice-led triad stabs (syncopated in the later choruses), full chord at the end.
            if big:
                for beat, length in STABS[lvl]:
                    t = t0 + beat * BEAT
                    tri = voice_lead(voicing["horns"], tl.at(t), 55, 72)
                    voicing["horns"] = tri
                    for tone in tri:
                        put("horns", t, tone, BEAT * length * 0.8)
            elif name == "outro":
                if final_hit:
                    for tone in segs[0][2].tones(50, 74):   # D F# B D F# B D
                        put("horns", t0, tone, HOLD + 0.4)
                else:
                    for s0, s1, chord, _ in segs:
                        tri = voice_lead(voicing["horns"], chord, 55, 72)
                        voicing["horns"] = tri
                        for tone in tri:
                            put("horns", s0, tone, BEAT * 1.45)

            # Drums: tuned kick/toms/impact; double kick in chorus 3; the outro builds into the hit.
            if name == "intro":
                if last_of(i, prog):
                    fill(t0)
            elif name == "verse":
                if last_of(i, prog):
                    fill(t0)
                else:
                    for beat in (0, 2):
                        add_drum(t0 + beat * BEAT, "kick", 0.88, pitch=tonic)
                    for beat in (1, 3):
                        add_drum(t0 + beat * BEAT, "snare", 0.62, snare_seed)
                        snare_seed += 1
                    for beat in range(4):
                        add_drum(t0 + beat * BEAT, "hat", 0.42, bar * 4 + beat)
            elif big:
                for beat in KICKS[lvl]:
                    add_drum(t0 + beat * BEAT, "kick", 1.0 if beat % 1 == 0 else 0.78, pitch=tonic)
                for beat in (1, 3):
                    add_drum(t0 + beat * BEAT, "snare", 0.88, snare_seed)
                    snare_seed += 1
                for k in range(8):
                    beat = k * 0.5
                    kind = "open" if beat == 3.5 else "hat"
                    add_drum(t0 + beat * BEAT, kind, 0.54, bar * 8 + k)
                if i % 4 == 0:
                    add_drum(t0, "crash", 0.55 + 0.1 * lvl, bar)
                if i == 0 and lvl >= 2:          # a big entrance for choruses 2 and 3
                    add_drum(t0, "impact", 0.85, 60 + lvl, pitch=tonic)
                if i in (3, 7):
                    run = tone_run(tl.at(t0 + 3 * BEAT), 3)
                    for k, beat in enumerate((2.5, 3.0, 3.5)):
                        add_drum(t0 + beat * BEAT, "tom", 0.48 + 0.16 * k,
                                 bar * 10 + k, pitch=run[k])
            elif name == "bridge":
                if last_of(i, prog):
                    fill(t0)
                elif i == 0:
                    add_drum(t0, "kick", 0.58, pitch=tonic)
            elif name == "outro":
                if i == 0:
                    add_drum(t0, "kick", 0.88, pitch=tonic)
                    add_drum(t0, "crash", 0.6, 20)
                elif i == 1:
                    run = tone_run(tl.at(t0 + 2 * BEAT), 2)
                    for k, beat in enumerate((2, 3)):
                        add_drum(t0 + beat * BEAT, "tom", 0.55 + 0.12 * k,
                                 40 + k, pitch=run[k])
                elif i == 2:
                    for k, beat in enumerate((0, 1, 2, 3)):
                        t = t0 + beat * BEAT
                        add_drum(t, "tom", 0.50 + 0.12 * k, 50 + k,
                                 pitch=tone_run(tl.at(t), 4)[k])
                elif i == 3:
                    add_drum(t0, "kick", 0.9, pitch=tonic)
                    fill(t0 + BEAT, 3)                  # snare roll swells into the hit
                elif final_hit:
                    add_drum(t0, "impact", 1.0, 77, pitch=tonic)
                    add_drum(t0, "crash", 1.0, 78)
                    add_drum(t0, "kick", 1.0, pitch=tonic)
                    add_drum(t0 + 4 * BEAT, "crash", 0.45, 79)

            # Harp: delicate arpeggios in the intro; elsewhere only short rising flourishes
            # that lead the ear into the next phrase, and a descending one on the last chord.
            if final_hit:
                chord = segs[0][2]
                for k, m in enumerate(sorted(chord.tones(55, 86), reverse=True)[:12]):
                    put_pluck("arp_a", t0 + k * BEAT / 4, m, 1.2)
                for k, m in enumerate(chord.voice(53)):
                    put_pluck("arp_a", t0 + 4 * BEAT + k * BEAT, m, 2.0)
            elif name == "intro":
                for k, idx in enumerate(ARP_8):
                    t = t0 + k * BEAT / 2
                    put_pluck("arp_a", t, tl.at(t).voice(60)[idx], 0.9)
            elif (big and i % 4 == 3) or (name == "outro" and i in (1, 3)):
                for k in range(4):
                    t = t0 + 3 * BEAT + k * BEAT / 4
                    put_pluck("arp_a", t, tl.at(t).voice(65)[k], 1.0)

    return ev


def last_of(i, prog):
    return i == len(prog) - 1


def audit_events(ev, tl):
    """Check every part against the chord timeline. Returns {part: [problems]}"""
    report = {}
    extra = lambda t: {ev["sev"][tl.start_of(t)]} if tl.start_of(t) in ev["sev"] else set()
    for part in ("lead", "lead2"):
        notes = [(t, kw["dur"], kw["midi"]) for t, kw in ev[part]]
        report[part] = theory.audit(notes, tl, mode="key")
    for part in ("harmony", "flute", "horns", "cello", "bass", "guitar", "ostinato", "trem"):
        notes = [(t, kw["dur"], kw["midi"]) for t, kw in ev[part]]
        report[part] = theory.audit(notes, tl, mode="chord")
    notes = [(t, kw["dur"], kw["midi"]) for t, kw in ev["choir"]]
    report["choir"] = theory.audit(notes, tl, mode="chord", ring=0.2, extra=extra)
    notes = [(t, d, m) for t, m, d in ev["arp_a"]]
    report["arp_a"] = theory.audit(notes, tl, mode="chord", ring=0.15)
    pad = [(t, kw["dur"], m) for t, kw in ev["pad"] for m in kw["midis"]]
    report["pad"] = theory.audit(pad, tl, mode="chord", ring=0.2, extra=extra)
    return report


def _audio(y):
    return pq.Audio(np.asarray(y, dtype=np.float32), FS)


def render_stem(events, inst):
    return pq.Score(sorted(events, key=lambda event: event[0])).render(inst)


# The instrument behind each part. Shared by build_scene() and the web panel, so a
# part sounds the same in the finished render and when it is edited on the map.
STEM_VOICES = {
    "lead": lambda midi, dur: _audio(ins.lead(midi, dur)),
    "lead2": lambda midi, dur: _audio(ins.horn(midi, dur)),
    "harmony": lambda midi, dur: _audio(ins.violin(midi, dur)),
    "flute": lambda midi, dur: _audio(ins.flute(midi, dur)),
    "horns": lambda midi, dur: _audio(ins.horn(midi, dur)),
    "cello": lambda midi, dur: _audio(ins.cello(midi, dur)),
    "pad": lambda midis, dur, attack, release: _audio(
        ins.pad_chord(midis, dur, attack=attack, release=release)),
    "bass": lambda midi, dur: _audio(ins.bass_note(midi, dur)),
    "drums": lambda kind, vel, seed=0, pitch=None: _audio(
        ins.drum_hit(kind, vel, seed, pitch=pitch)),
    "choir": lambda midi, dur: _audio(ins.choir(midi, dur)),
    "ostinato": lambda midi, dur: _audio(ins.spiccato(midi, dur)),
    "trem": lambda midi, dur: _audio(ins.spiccato(midi, dur)),
}
STEM_NAMES = ("lead", "lead2", "harmony", "flute", "horns", "cello", "pad", "bass",
              "drums", "arp_a", "guitar_l", "guitar_r", "choir", "ostinato", "trem")


def render_named_stem(name, ev):
    """Render one part (a name from STEM_NAMES) from the event lists `ev`"""
    if name == "arp_a":
        return pluck_stem(ev["arp_a"], t60=1.55, damping=0.38, fc=3800.0)
    if name in ("guitar_l", "guitar_r"):
        seed = 1 if name == "guitar_l" else 2       # different takes, so L/R sound double-tracked
        return render_stem(ev["guitar"], lambda midi, dur, mute, power: _audio(
            ins.guitar(midi, dur, mute=mute, power=power, seed=seed)))
    return render_stem(ev[name], STEM_VOICES[name])


def pluck_stem(notes, t60, damping, fc):
    """Harp: ECHO's tuned Karplus-Strong string, darkened slightly after rendering."""
    if not notes:
        return _audio(np.zeros(1, dtype=np.float32))
    audio = sources.pluck_line(sorted(notes), t60=t60, damping=damping,
                               pick_position=0.15, release=0.03)
    y = np.asarray(audio.as_mono().samples[:, 0], dtype=np.float64)
    alpha = dsp.cutoff_to_alpha(fc, FS)
    return _audio(dsp.one_pole(dsp.one_pole(y, alpha), alpha))


def cloud_source(path, tl):
    """Bridge material: a user recording, or the bridge's own chords as strings.

    The generated source holds one string chord per bridge bar, in order, and the
    cloud's `position` sweeps through it at the speed of the music, so the grains
    play F, G, F, E when the harmony does (a single fixed chord clashed with G and E).
    """
    if path:
        return pq.Audio.from_file(str(path))
    t_b = 20 * BAR
    chords = [tl.at(t_b + (k + 0.5) * BAR) for k in range(4)]
    return _audio(np.concatenate(
        [ins.pad_chord(c.voice(53), BAR, fc=2600.0, attack=0.08, release=0.08)
         for c in chords]))


def cloud_position(n_bars=4):
    """Read position for the generated cloud source: stays inside each bar's chord
    and jumps (equal keyframe times) at the barline, instead of sliding through the
    boundary where two chords would blend."""
    pts = []
    for k in range(n_bars):
        pts.append((k * BAR, (k + 0.06) / n_bars))
        pts.append(((k + 1) * BAR, (k + 0.94) / n_bars))
    return Curve(pts)


# Gain automation keyframes in (bar, dB). Edited here, they change both the rendered
# composition and the "Full composition" scene in the web panel.
GAIN_BARS = {
    "pad": [(0, -13), (4, -12.5), (12, -11), (20, -12), (24, -8.5), (25, -11), (40, -10), (44, -8)],
    "horns": [(0, -8), (24, -6.5), (32, -5.5), (40, -5.5), (44, -4.5)],
    # The melody steps back as the orchestra fills in: loud in the verse, then
    # progressively lower so strings, brass and harp can be heard (up again for the last note).
    "lead": [(0, -1.5), (4, -2.5), (12, -4.5), (20, -6.5), (24, -8), (32, -9), (40, -8), (44, -6)],
    "harmony": [(0, -13), (11, -13), (12, -7.5), (32, -6), (44, -5.5)],
    "cello": [(0, -8), (24, -8), (32, -7.5), (44, -6.5)],
    "guitar": [(0, -16), (11, -16), (12, -11), (24, -10), (32, -9), (40, -9), (44, -8)],
    "choir": [(0, -12), (24, -10), (32, -8), (44, -6)],
    "ostinato": [(0, -15), (24, -15), (32, -13)],
    "trem": [(0, -18), (20, -18), (24, -8)],
}
LEAD_SEND_BARS = [(0, 0.24), (40, 0.28), (46, 0.42)]
BRIDGE_START = 20 * BAR
BRIDGE_LEN = 4 * BAR


def gain_curve(name):
    return Curve([(b * BAR, v) for b, v in GAIN_BARS[name]], "smoothstep")


def cloud_motion():
    """The granular cloud spirals in from 14 m to 3 m while circling the listener once"""
    t_b, n_b = BRIDGE_START, BRIDGE_LEN
    return PolarPath(
        distance=Curve([(t_b, 14), (t_b + n_b, 3)], "smoothstep"),
        azimuth=Curve([(t_b, 270), (t_b + n_b, 630)]))


def build_scene(source_path=None, tl=None):
    tl = tl or build_timeline()
    ev = build_events(tl)
    e = Echo(fs=FS)
    e.room = Room(width=20, depth=16, absorption=0.3)
    e.reverb = ReverbSettings(kind="fdn", t60=3.5, damping=0.42, level_db=-8.5)
    e.delay = DelaySettings(enabled=True, time=0.75 * BEAT,
                            feedback=0.28, level_db=-19.0)

    # doppler=0: a pitched source that moves must not bend its pitch.
    still = Propagation(doppler=0.0, air_absorption=0.5)
    gentle = Propagation(doppler=0.0, air_absorption=1.5)

    stems = {name: render_named_stem(name, ev) for name in STEM_NAMES}

    def at_bar(bar):
        return bar * BAR

    # Dynamics are ECHO automation curves (gain in dB, reverb send 0..1), not baked in.
    # Their keyframes are the GAIN_BARS / LEAD_SEND_BARS tables above.
    smooth = "smoothstep"
    pad_gain, horn_gain, lead_gain = gain_curve("pad"), gain_curve("horns"), gain_curve("lead")
    harmony_gain, cello_gain = gain_curve("harmony"), gain_curve("cello")
    guitar_gain, choir_gain = gain_curve("guitar"), gain_curve("choir")
    ostinato_gain, trem_gain = gain_curve("ostinato"), gain_curve("trem")
    lead_send = Curve([(b * BAR, v) for b, v in LEAD_SEND_BARS], "smoothstep")

    # Foreground: melody and rhythmic foundation.
    e.add_source(stems["lead"], "lead", motion=Static(0, 2.5), loop=False,
                 gain_db=-1.5, send=0.24, prop=still,
                 automation={"send": lead_send, "gain_db": lead_gain})
    e.add_source(stems["lead2"], "octave horn", motion=Orbit(radius=3, speed=0.03),
                 loop=False, gain_db=-11, send=0.38, prop=gentle)
    e.add_source(stems["harmony"], "bowed harmony", motion=Orbit(radius=2.8, speed=-0.025),
                 loop=False, gain_db=-7.5, send=0.48, prop=gentle,
                 automation={"gain_db": harmony_gain})
    e.add_source(stems["flute"], "flute responses", motion=Orbit(radius=6, speed=0.045),
                 loop=False, gain_db=-11.5, send=0.52, prop=gentle)
    e.add_source(stems["horns"], "French horns", motion=Static(-3.0, 2.0),
                 loop=False, gain_db=-7.5, send=0.42, prop=gentle,
                 automation={"gain_db": horn_gain})
    e.add_source(stems["drums"], "orchestral percussion", motion=Static(0, 2.0),
                 loop=False, gain_db=-3.5, send=0.12, prop=still)
    e.add_source(stems["bass"], "bass", motion=Static(0, 1.5), loop=False,
                 gain_db=-7.0, send=0.04, prop=still)

    # Moving inner voices: cello ostinato, wide string pad, and opposing harps.
    e.add_source(stems["cello"], "low strings", motion=Orbit(radius=4.0, speed=0.018),
                 loop=False, gain_db=-7.0, send=0.34, prop=gentle,
                 automation={"gain_db": cello_gain})
    e.add_source(stems["pad"], "string pad", motion=Orbit(radius=7, speed=0.02),
                 loop=False, gain_db=-11, send=0.62, prop=gentle,
                 automation={"gain_db": pad_gain})
    e.add_source(stems["arp_a"], "harp", motion=Orbit(radius=4.5, speed=0.05),
                 loop=False, gain_db=-7, send=0.35, prop=gentle)

    # Rock and orchestral layers: double-tracked guitars, choir, spiccato strings.
    for nm, pos in (("guitar_l", (-5.0, 1.5)), ("guitar_r", (5.0, 1.5))):
        e.add_source(stems[nm], nm.replace("_", " "), motion=Static(*pos), loop=False,
                     gain_db=-10, send=0.12, prop=still, automation={"gain_db": guitar_gain})
    e.add_source(stems["choir"], "choir", motion=Orbit(radius=7, speed=0.015), loop=False,
                 gain_db=-10, send=0.6, prop=gentle, automation={"gain_db": choir_gain})
    e.add_source(stems["ostinato"], "string ostinato", motion=Static(-3.5, 3.0), loop=False,
                 gain_db=-11, send=0.25, prop=still, automation={"gain_db": ostinato_gain})
    e.add_source(stems["trem"], "tremolo strings", motion=Orbit(radius=5, speed=-0.02), loop=False,
                 gain_db=-10, send=0.45, prop=gentle, automation={"gain_db": trem_gain})

    # Bridge: granular strings spiral inward while the filtered-noise riser grows.
    t_b, n_b = at_bar(20), 4 * BAR
    cloud = grain_cloud(
        cloud_source(source_path, tl), n_b, fs=FS,
        grain_ms=Curve([(0, 140), (n_b, 38)], smooth),
        density=Curve([(0, 8), (n_b, 95)], smooth),
        # With the generated source this reads F, G, F, E in step with the bars.
        position=cloud_position() if not source_path
        else Curve([(0, 0.1), (n_b, 0.8)]),
        position_jitter=0.01 if not source_path else 0.03,
        pitch_spread=0.0 if not source_path else 0.08,
        pitches=[-12, 0, 0, 12], reverse_prob=0.15, seed=7
    )
    e.add_source(
        cloud, "granular cloud", start=t_b, loop=False, send=0.82, prop=gentle,
        motion=cloud_motion(),
        automation={"gain_db": Curve([(t_b, -23), (t_b + n_b, -7)], smooth)}
    )
    for name, start, secs, seed in (
        ("riser (intro)", 2 * BAR, 2 * BAR, 3),
        ("riser (bridge)", t_b, n_b, 5),
        ("riser (finale)", 42 * BAR, 2 * BAR, 11),
    ):
        e.add_source(
            _audio(ins.riser(secs, f_hi=6500.0, seed=seed)), name, start=start, loop=False,
            gain_db=-9.5, send=0.38,
            motion=Flyby(-30, 3, 30, 3, duration=secs, start=start)
        )
    return e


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

    timeline = build_timeline()
    report = audit_events(build_events(timeline), timeline)
    for part, problems in report.items():
        print(f"  harmony audit {part:8s} {'ok' if not problems else problems[:3]}")
    if any(report.values()):
        raise SystemExit("a part leaves the chord progression; fix before rendering")

    scene = build_scene(args.source, timeline)
    audio = mastering.master(scene.render(N_BARS * BAR + RING_OUT),
                             lowpass_hz=9000.0, drive=1.6, fade_out=2.0)
    audio.write(args.out)
    print(f"wrote {args.out}")
    check_submission(args.out)
