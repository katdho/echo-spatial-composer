"""ECHO: a spatial delay-line instrument built on pyquist

Package layout:
  dsp.py      delay-line building blocks (fractional delay, reverbs, plucked string)
  spatial.py  sound paths, the room, and the binaural propagation model
  engine.py   the Echo class: sources + room + reverb + delay -> stereo render
  sources.py  built-in sounds (plucked strings, noise ticks)
  instruments.py  orchestral voices (violin, horn, cello, flute, pad, bass, percussion)
  theory.py   chords, keys, and chord-aware harmony so every part stays in tune with the progression
  mastering.py  soft clip, filter, fades and peak level for the final mix
  granular.py granular synthesis: grain clouds from any recording or generated sound
  automation.py  keyframe curves for gain, send, Doppler, delay feedback, and position
  schedule.py  the composition scheduler: when each sound plays (clips) and moves, as one pq.Score
  webui.py    local web server for the browser control panel (no DSP)
Import the public names from here:  from echo import Echo, Orbit, ReverbSettings
"""

from echo import automation, dsp, granular, instruments, mastering, schedule, sources, theory
from .automation import Curve, KeyframePath, PolarPath
from .granular import grain_cloud, granulate
from .engine import DelaySettings, Echo, ReverbSettings, Source
from .theory import Chord, Key, Timeline, harmonize, harmonize_line, voice_lead, seventh_pc, scale_run
from .spatial import (MOTIONS, Flyby, Oscillate, Orbit, Propagation, Room, Spiral,
                      Static, Waypoints)

__all__ = ["Echo", "Source", "ReverbSettings", "DelaySettings", "Room", "Propagation",
           "Static", "Orbit", "Spiral", "Oscillate", "Flyby", "Waypoints", "MOTIONS",
           "Chord", "Key", "Timeline", "harmonize", "harmonize_line", "voice_lead", "seventh_pc", "scale_run", "Curve", "KeyframePath", "PolarPath", "grain_cloud", "granulate",
           "automation", "dsp", "granular", "schedule", "sources", "instruments", "theory", "mastering"]