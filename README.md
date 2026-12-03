# ECHO: Spatial Audio Instrument

ECHO is an interactive spatial audio instrument. You place sounds in a virtual room, move them around a listener, and it renders a binaural stereo mix with distance, head-shadow, Doppler, wall-reflection, reverb and echo cues.

It ships with a complete 75-second orchestral composition, **"Ascension"**. The piece is written in Python and rendered through ECHO, and every one of its instruments is also available on its own as a sound you can place in your own scenes.

**Try it in the browser:** [echo-spatial-composer.onrender.com](https://echo-spatial-composer.onrender.com/). Use headphones: the 3-D effect only works in your ears, not on speakers.

## Sample Composition

[`sample-composition/composition.wav`](sample-composition/composition.wav) is "Ascension", a fantasy-anime-style overture: 46 bars at 150 BPM, modulating from A minor to B minor, with 19 spatialized sources (lead, strings, horns, choir, harp, guitars, percussion, a granular cloud and noise risers). See [`sample-composition/COMPOSITION.md`](sample-composition/COMPOSITION.md) for notes on the piece.

The same piece opens in the web panel as the **Full composition** example scene, where every instrument is a separate, editable sound.

## Features

- **Binaural spatialization:** interaural time difference (ITD), distance attenuation, air absorption and head shadow, all from a per-ear fractional delay line.
- **Doppler shift:** physical by default, adjustable from 0 (off) to 4x, and automatable over time.
- **Room acoustics:** first-order image-source wall reflections in a rectangular room.
- **Reverb and echo:** an 8-line feedback delay network (FDN) or a Schroeder reverb, plus a stereo ping-pong delay.
- **Motion:** Static, Orbit, Spiral, Oscillate, Flyby and Waypoints trajectories, plus keyframed paths in x/y or in distance and angle.
- **Automation:** keyframe curves (linear or smoothstep) for volume, reverb send, Doppler, echo feedback and position.
- **Arrangement:** a timeline of clips per sound. Move, trim, cut and re-enter sounds, and see where sounds overlap.
- **Synthesis:** a sub-sample-tuned Karplus–Strong string, additive and formant voices (lead, violin, horn, cello, flute, choir, pad), a distorted guitar, tuned percussion, noise risers, and granular synthesis from any sound.
- **Music theory helpers:** chord timelines, voice leading, Viterbi harmonization and a harmony audit, so every generated part stays in key.
- **Browser control panel:** example scenes, instrument cards with instant previews, a draggable room map, live re-rendering while you listen, A/B against the previous render, and WAV export.
- **Mastering:** soft clip, low-pass, fades and peak normalization for a finished mix.

## Requirements

- Python 3.10 or newer (the Docker image uses 3.12)
- The packages in `requirements.txt`: `numpy`, `pyquist` and `matplotlib`
- On Linux, the PortAudio library (`libportaudio2`), which pyquist's audio-device support needs at import time
- A modern web browser and headphones

## Installation

```bash
git clone https://github.com/katdho/echo-spatial-audio.git
cd echo-spatial-audio
pip install -r requirements.txt
```

On Debian or Ubuntu, also install PortAudio:

```bash
sudo apt-get install libportaudio2
```

## Running ECHO

Start the web panel from the repository root:

```bash
python src/app.py
```

The panel opens at `http://127.0.0.1:8765/` (or the next free port). Options: `--port 9000` and `--no-browser`.

On the first run, ECHO renders the audio for every card's Preview button before the page opens. This takes a minute or two. The files are kept in `src/previews/`, so later runs start straight away.

### Using the panel

1. **Choose sounds.** Open an example scene (including the Full composition), or click instrument cards to add sounds. You can also upload a recording or enter a Freesound ID. Press **Preview** on any card to hear it first.
2. **Shape the scene.** Drag sounds on the room map. Set movement, level and spatialization for each sound, and room, reverb and echo for the scene. Under the map, the **Arrangement** tab sets when each sound plays and the **Automation** tabs change settings over time.
3. **Listen.** Press **Render and play**. With **Live update** on, every later change re-renders in the background and swaps in at the same playback position. **Hear previous** compares against your last render, and **Export WAV** saves the mix.

## Rendering from the Command Line

Demo scenes (written to `src/renders/`):

```bash
python src/demo.py                  # five demo scenes
python src/demo.py --files a.wav    # use your own recording in the cathedral demo
python src/demo.py --play           # play each render after writing it
```

The composition:

```bash
python src/composition.py --out sample-composition/composition.wav
python src/composition.py --source my.wav --out my_mix.wav   # your recording as the bridge's grain cloud
```

The composition script checks every part against the chord progression before rendering, and checks the finished file afterwards: stereo, 44.1 or 48 kHz, 16 or 24 bit, peak between -3 and 0 dBFS, 60 to 120 s long, and no silence longer than 5 s.

Card previews, ahead of time:

```bash
python src/prerender.py           # render missing or out-of-date previews
python src/prerender.py --force   # render all of them again
```

## Running Tests

```bash
python src/tests.py
```

The suite has 57 tests covering DSP against reference recurrences, physical behavior (ITD, Doppler, T60), instrument tuning, harmony, automation, granular synthesis, scheduling, previews and the web backend. The browser-timeline test runs under Node.js and is skipped if `node` is not installed. A full run takes about 1–2 minutes.

## Example Renders

`src/renders/` holds the output of `demo.py`:

| Render | Demonstrates |
|---|---|
| `1_doppler_flyby.wav` | A ticking source flies past: ITD, Doppler pitch drop and loudness change |
| `2_orbiting_strings.wav` | A plucked arpeggio orbits the listener in a small room with FDN reverb and ping-pong echo |
| `3_distant_cathedral.wav` | Bells spiral in a huge, dark room with a seven-second reverb |
| `4_composition_sketch.wav` | Five layers enter one by one, moving in opposite directions, ending with a fly-by |
| `5_automation.wav` | Keyframes drive a string's position, volume, reverb send and Doppler, and the echo's feedback |

`src/previews/` holds the short clips that the website's Preview buttons play: one per example scene and one per instrument card.

## Deployment

The included `Dockerfile` runs the app on Python 3.12 with PortAudio installed. When a `PORT` environment variable is present (as on Render), ECHO binds to `0.0.0.0` on that port, doesn't open a browser, and prepares previews in the background so the port opens quickly. The live version runs at [echo-spatial-composer.onrender.com](https://echo-spatial-composer.onrender.com/).

## Project Structure

```text
echo-spatial-audio/
├── .gitattributes
├── .gitignore
├── Dockerfile                  # Container for deployment (Python 3.12 + PortAudio)
├── README.md                   # This file
├── TECHNICAL.md                # Algorithms, architecture, API and testing
├── requirements.txt            # numpy, pyquist, matplotlib
│
├── sample-composition/
│   ├── COMPOSITION.md          # Notes on "Ascension"
│   └── composition.wav         # The finished, mastered piece
│
└── src/
    ├── app.py                  # Starts the web panel
    ├── composition.py          # "Ascension": harmony, notes, mix and master
    ├── demo.py                 # Renders the five demo scenes
    ├── prerender.py            # Renders card previews ahead of time
    ├── tests.py                # Test suite
    │
    ├── echo/                   # The ECHO Python package
    │   ├── __init__.py         # Public API
    │   ├── engine.py           # Echo scene and renderer
    │   ├── spatial.py          # Trajectories, room, binaural propagation
    │   ├── dsp.py              # Delay lines, filters, Karplus–Strong, reverbs, ping-pong
    │   ├── automation.py       # Keyframe curves and keyframed paths
    │   ├── schedule.py         # Clips and movement as one pyquist Score
    │   ├── sources.py          # Built-in plucked strings and noise ticks
    │   ├── instruments.py      # The composition's synthesized voices and drums
    │   ├── theory.py           # Chords, keys, voice leading, harmony audit
    │   ├── granular.py         # Granular synthesis
    │   ├── mastering.py        # Final-mix polish
    │   ├── clips.py            # Cuts silence-free clips from long parts
    │   ├── showcase.py         # Exposes composition.py to the panel
    │   ├── previews.py         # Pre-rendered Preview audio
    │   ├── webui.py            # HTTP server and API
    │   └── web/
    │       ├── index.html
    │       ├── style.css
    │       └── js/             # app, state, controls, scene, audio, preview,
    │                           # timeline, scheduler, automation, setup
    │
    ├── renders/                # demo.py output (5 WAV files)
    └── previews/               # Preview clips for the website's cards
```

## Technical Documentation

For the signal-processing algorithms, software architecture, HTTP API, design decisions and testing, see [TECHNICAL.md](TECHNICAL.md).
