# ECHO: Technical Documentation

## 1. Project Overview

ECHO is an interactive spatial audio instrument for creating and exploring sound in a virtual 2D room. Sound sources are placed and moved around a listener at the centre of the room, and the scene is rendered as binaural stereo.

The project has three parts:

- **The `echo` Python package** synthesizes sounds, models how each one reaches the listener's ears, adds room reflections, reverb and echo, and renders the finished scene. It also includes music-theory, granular-synthesis, automation, scheduling and mastering modules.
- **A browser control panel** for building and editing scenes, served by a small Python HTTP server. Every sound is made and rendered in Python, and the browser handles only controls and drawing.
- **"Ascension" (`src/composition.py`)**, a 75-second orchestral piece built entirely with ECHO. It is the panel's Full composition scene and the source of its instrument cards. The rendered result is in `sample-composition/composition.wav`.

A live deployment runs at [echo-spatial-composer.onrender.com](https://echo-spatial-composer.onrender.com/).

## 2. System Architecture

```text
Browser (index.html + js/)                    Python (src/echo/)
──────────────────────────                    ──────────────────
scene state S (JSON) ──POST /api/scene──────► webui.scene_paths ─► trajectories + schedule
                     ──POST /api/render─────► webui.render_samples
                                                 build_echo (clamps every value)
                                                 make_audio (synthesis, cached)
                                                 Echo.render (engine.py)
                                                 mastering.master (if "Final polish")
                     ◄──── WAV + X-* headers ─┘
card Preview buttons ──GET /api/preview/<id>─► previews.py (pre-rendered WAV files)
```

### Backend

The backend:

- defines the sound catalog (`KINDS`) and example scenes (`PRESETS`)
- generates and caches source audio
- turns the browser's JSON scene into an `Echo` scene, clamping every number to a safe range
- renders scenes to stereo WAV
- computes trajectories and the clip schedule for the map and the arrangement
- pre-renders and serves card previews

The server is Python's `ThreadingHTTPServer`. Locally it listens on `127.0.0.1:8765`, and tries the next 19 ports if that one is taken. When a `PORT` environment variable is set (as on Render), it binds `0.0.0.0` on exactly that port.

### Frontend

The frontend is plain ES modules with no build step and no framework. It keeps one scene-state object, draws the room map and timeline on `<canvas>` elements, and requests renders.

## 3. Digital Signal Processing

### 3.1 Coordinate System

All positions are in metres, seen from above. The listener is at the origin facing +y, with +x to the listener's right. The ears are at (±0.0875, 0): a head width of 17.5 cm. The speed of sound is 343 m/s.

### 3.2 Binaural Propagation (`spatial.propagate`)

Each source is a mono signal with a trajectory `(x(t), y(t))`. For each ear:

1. **Distance and delay.** The distance from the source to that ear sets a time-varying fractional delay of `r_ear · fs / c` samples, read with linear interpolation (`dsp.fractional_delay`).
2. **ITD.** The two ears have different distances, so their delays differ. A source at 90° arrives about 22.5 samples (≈0.51 ms) earlier at the near ear.
3. **Doppler.** A delay that changes over time changes the read rate, which shifts pitch. ECHO separates out the common (both-ear) part of the delay change and scales it by the `doppler` setting: 1 is physical, 0 removes the pitch bend but keeps the interaural cues, and values above 1 exaggerate it. The setting can also be a per-sample curve.
4. **Distance attenuation.** Gain is `(1 / max(r, 1 m))^rolloff`, so a source never gets louder than its own gain by coming closer than 1 m.
5. **Air absorption and head shadow.** One one-pole low-pass per ear, with a cutoff that falls with distance, `20 kHz / (1 + 0.06·air·r)`. The far ear's cutoff is lowered by up to 85% according to how far to the side the source is. The cutoff is clamped to between 400 Hz and 0.45·fs.

### 3.3 Trajectories

| Trajectory | Behaviour |
|---|---|
| `Static` | Fixed position |
| `Orbit` | Circle around a centre (speed in revolutions per second, negative for clockwise) |
| `Spiral` | Orbit whose radius breathes smoothly between `r_min` and `r_max` |
| `Oscillate` | Sine sweep left and right |
| `Flyby` | Constant-velocity pass from one point to another, holding its position before and after |
| `Waypoints` | Timed points with cosine easing between them |
| `KeyframePath` | x and y as keyframe curves (the panel's Position automation) |
| `PolarPath` | Distance and azimuth as curves (0° ahead, 90° right), with no wrap-around, so 0→720° is two full turns |

### 3.4 Room and Early Reflections

`Room` is a rectangle centred on the listener. Using the image-source method, each wall mirrors the source into one first-order image source. Each image is propagated exactly like the direct sound, so it gets its own ITD, distance cues and Doppler, at a gain of `√(1 − absorption)`.

### 3.5 Reverb

Every source feeds a mono **reverb send bus** at its `send` level. The bus is pre-delayed and then fed to one of two reverbs:

- **FDN (default).** Eight delay lines (31.1 to 83.3 ms, scaled by `size`) mixed through a normalized Hadamard matrix. Each line has a decay gain `g_i = 10^(−3·M_i / (fs·T60))` and a one-pole damping filter, so high frequencies decay faster. Even lines feed the left output and odd lines the right.
- **Schroeder.** Four parallel feedback combs (29.7, 37.1, 41.1 and 43.7 ms), followed by two series all-pass filters (5 ms and 1.7 ms, g = 0.7). The right channel is the same signal delayed by 23 samples.

**Level calibration:** the reverb return is divided by the square root of the reverb's own impulse-response energy (`dsp.unit_energy`). This makes `level_db` mean the same loudness at any decay time or size.

### 3.6 Ping-Pong Delay

```text
yL[n] = xL[n] + g[n]·yR[n−M]
yR[n] = xR[n] + g[n]·yL[n−M]
```

Each repeat crosses to the other ear. The feedback `g` can be a per-sample automation curve, and it is capped at 0.95.

### 3.7 Block-Based Recurrences

Feedback recurrences are evaluated in NumPy blocks no longer than their shortest delay. Each sample in a block then depends only on samples finished in earlier blocks, so the result is exact rather than approximate. This applies to `feedback_delay`, the all-pass, Karplus–Strong, ping-pong and the FDN. `one_pole` works in 64-sample chunks, uses a closed-form cumulative sum within each chunk, and carries its state across chunks with a short loop. The tests check these against literal sample-by-sample loops.

### 3.8 Karplus–Strong Plucked String (`dsp.pluck`)

```text
y[n] = x[n] + g·((1−d)·y[n−M] + d·y[n−M−1])
```

A noise burst excites a delay loop. `g` gives a 60 dB decay in `t60` seconds, and `d` (0 to 0.5) is the low-pass damping. A `pick_position` comb removes the harmonics a pluck at that point on the string would not excite.

**Sub-sample tuning:** the loop length `M + d` must be an integer plus a fixed fraction, so an untuned string can miss its pitch by about 25 cents at 1.3 kHz, and by more higher up. ECHO generates the note at the loop's exact pitch and then resamples it with Catmull–Rom cubic interpolation to land on the target. The tests check that notes from A2 to C7 are within 3 cents. A `release` fade stops notes that the score cuts short from clicking.

### 3.9 Synthesized Instruments (`instruments.py`)

Every voice returns a mono note at 44.1 kHz from a MIDI pitch, with no samples.

| Technique | Voices |
|---|---|
| Band-limited additive saw (sine harmonics, zero-mean vibrato), detuned layers, one-pole low-pass, ADSR | lead, violin, horn, cello, spiccato, string pad |
| Sine-based | flute, bass |
| Karplus–Strong → tanh amp → cabinet filters | distorted guitar (power chords and palm mutes) |
| Detuned saw ensemble shaped by three Gaussian vowel formants (800/1150/2800 Hz) | choir "ah" |
| Falling-pitch sines tuned to a MIDI note, and shaped noise | kick, tom, impact, snare, hats, crash |
| Noise through a rising low-pass | riser |

### 3.10 Granular Synthesis (`granular.py`)

Short Hann-windowed grains are read from a source at a chosen position (with jitter), at a playback ratio (with random detune, an optional pitch set, and optional reverse playback), then overlap-added. Grain size, density, position and rate can each be a constant or a function of time. Output is divided by the square root of the number of overlapping grains, so density changes the texture rather than the loudness.

### 3.11 Automation (`automation.py`)

A `Curve` is a list of `(time, value)` keyframes on scene time, evaluated for a whole array of times at once:

- It holds the first value before the first keyframe and the last value after the last keyframe.
- Two keyframes at the same time make a jump.
- Each segment is linear or smoothstep, `s(u) = 3u² − 2u³`, which eases in and out with zero slope at both ends.
- A curve replaces the parameter's fixed value, and is clamped to the parameter's range.

| Parameter | Scope | Range |
|---|---|---|
| `gain_db` | source | −120 to +24 dB |
| `send` | source | 0 to 1 |
| `doppler` | source | 0 to 4 |
| `delay_feedback` | scene | 0 to 0.95 |
| position | source | `KeyframePath` / `PolarPath` motion |

### 3.12 Scheduling (`schedule.py`)

Each sound has a list of clips `(start, end, offset)`. One `pyquist.Score` holds every sound's clips (play events) and movement (move events). The engine renders each sound's clips through `Score.render`, and the panel's timeline is drawn from the same Score, so what you see and what you hear always agree.

Cleaning the clip list clamps clips to the scene, drops any shorter than 20 ms, and merges overlapping clips and the two halves of a fresh cut. A clip that starts partway into its sound gets a 5 ms fade-in. A sound with no clip list plays from its Start Time to the end of the scene. Automation and motion run on scene time, so a sound that re-enters is wherever its path has taken it.

### 3.13 Music Theory (`theory.py`)

- **`Timeline`:** which chord and key are sounding at each moment.
- **`Chord.nearest`, `tones`, `voice`:** chord-tone lookup.
- **`voice_lead`:** the triad voicing that moves least from the previous one.
- **`harmonize_line`:** a Viterbi search for a harmony line in thirds and sixths that stays below the melody, moves by small steps, and avoids parallel fifths and octaves.
- **`audit`:** checks finished parts against the timeline. Accompaniment must play chord tones, and melodies must stay in the key.

### 3.14 Mastering (`mastering.py`)

The mastering chain normalizes, applies a tanh soft clip, runs a two-pole low-pass, fades in and out, and normalizes to −1 dBFS. The composition uses `drive=1.15`, a 12.5 kHz low-pass and a 2 s fade-out. The panel applies the same settings when a scene's **Final polish** is on.

## 4. Rendering Pipeline (`Echo.render`)

1. Build the schedule (one `pq.Score`) from every source's clips.
2. For each source:
   1. Lay its audio along the scene with `Schedule.track_audio`, looping or playing once, and fading out each clip.
   2. Resolve gain, Doppler and send as fixed values or per-sample curves, and apply the gain.
   3. Evaluate the trajectory and propagate the direct sound and four wall images into the stereo dry mix.
   4. Add the signal to the reverb send bus at its send level.
3. Add the ping-pong echoes of the dry mix.
4. Pre-delay the send bus, run the reverb, calibrate its level and add it.
5. Normalize to the master peak (−1 dBFS).

A tail is added automatically: the reverb's T60 plus its pre-delay, or the time for the echoes to fall 60 dB (up to 12 s), whichever is longer, capped at 14 s.

The web server renders without normalizing, boosts by 4×, and peak-limits to 0.95. With **Final polish** on, it applies `mastering.master` instead.

## 5. Card Previews (`previews.py`)

Every card on the setup screen has a Preview button: 6 example scenes and 15 instrument sounds, 21 in all. Scene previews are rendered exactly as **Render and play** renders them. Instrument previews are a silence-free clip cut from the instrument's part (`clips.pure_clip`), 4–10 s long, loudness-normalized.

Each file is named `<id>-<fingerprint>.wav`. The fingerprint hashes every `.py` file in `echo/` and `composition.py`, together with the scene's settings. When code or a scene changes, the out-of-date files are deleted and rendered again, so a stale preview is never played. Responses support HTTP Range requests and are cached as immutable.

| Variable | Effect |
|---|---|
| `ECHO_PRERENDER` | `wait`: render before the server is announced (the local default). `bg`: render in the background (the default when `PORT` is set). `0`: render each preview the first time it is requested. |
| `ECHO_WARM` | `1`: pre-render the composition's parts in the background so the first full render is quick (the local default). `0`: skip this (the default on Render, to save memory). |
| `ECHO_PREVIEW_DIR` | Where previews are stored (default `src/previews/`) |

## 6. Software Architecture

### 6.1 Python Modules

| Module | Responsibility |
|---|---|
| `app.py` | Entry point: parses `--port` and `--no-browser`, and detects deployment through `PORT` |
| `composition.py` | "Ascension": form and harmony → notes → stems → hall → master |
| `demo.py` | Renders the five demo scenes to `renders/` |
| `prerender.py` | Renders card previews ahead of time (`--force` renders all of them again) |
| `tests.py` | Test suite (57 tests) |
| `echo/engine.py` | `Echo`, `Source`, `ReverbSettings`, `DelaySettings`, and the renderer |
| `echo/spatial.py` | Trajectories, `Room`, `Propagation`, and `propagate` |
| `echo/dsp.py` | Delay lines, filters, Karplus–Strong, soft clip, ping-pong, reverbs |
| `echo/automation.py` | `Curve`, `KeyframePath`, `PolarPath`, and parameter ranges |
| `echo/schedule.py` | Clip cleaning, spatial events, and `Schedule` (`pq.Score`) |
| `echo/sources.py` | `pluck_instrument`, `pluck_line`, `noise_bursts` |
| `echo/instruments.py` | Synthesized voices and percussion |
| `echo/theory.py` | `Chord`, `Key`, `Timeline`, harmonization, voice leading, `audit` |
| `echo/granular.py` | `granulate`, `grain_cloud` |
| `echo/mastering.py` | `master` |
| `echo/clips.py` | Audible-segment detection, `pure_clip`, loudness normalization |
| `echo/showcase.py` | Turns `composition.py` into catalog entries and the Full composition scene |
| `echo/previews.py` | Pre-rendered preview audio |
| `echo/webui.py` | Catalog, presets, input validation, rendering, and the HTTP server |

### 6.2 JavaScript Modules

| Module | Responsibility |
|---|---|
| `app.js` | Entry point: step bar, Build scene, Reset sliders, Start over, catalog load |
| `state.js` | Constants, the scene state `S`, UI state, helpers (no imports) |
| `controls.js` | Status line, sliders and toggles, the left (sound) and right (room/reverb/echo) panels |
| `scene.js` | `/api/scene`, and drawing and dragging on the room map |
| `audio.js` | Rendering, playback, shared playhead, live update, A/B, keyboard shortcuts |
| `preview.js` | Card Preview buttons and "Preview sounds", sharing one audio element |
| `timeline.js` | Arrangement model: clips, cuts, overlaps (no DOM, tested under Node) |
| `scheduler.js` | Arrangement editor under the map |
| `automation.js` | Keyframe editor: Volume, Reverb amount, Doppler, Echo repeats, Position |
| `setup.js` | Setup screen cards, example scenes, add-sound dialog, uploads, Freesound |

### 6.3 Limits and Validation

The server clamps every value before building a scene, so malformed input falls back to defaults instead of raising an error.

| Limit | Value |
|---|---|
| Sounds per scene | 24 |
| Scene length | 3–90 s (plus the effect tail) |
| Keyframes per curve or path | 256 |
| Clips per sound | 64 |
| Upload size | 100 MB |
| Positions | ±60 m |

## 7. HTTP API

| Method and path | Purpose |
|---|---|
| `GET /` | The control panel (static files from `echo/web/`) |
| `GET /api/catalog` | Sound kinds and example scenes, each with its preview URL and length |
| `POST /api/scene` | Sampled trajectories for the map, plus the schedule (`events`, `together`) for the timeline |
| `POST /api/render` | Renders the scene and returns `audio/wav` |
| `POST /api/upload?name=…` | Stores an uploaded file and returns `{id, name, seconds}` |
| `POST /api/probe` | Checks that a sound (for example a Freesound ID) can be loaded |
| `GET /api/preview/<id>` | Pre-rendered preview WAV, with Range support |

Render response headers:

| Header | Meaning |
|---|---|
| `X-Duration` | Length of the rendered audio in seconds, including the tail |
| `X-Render-Seconds` | Server time spent rendering |
| `X-Change` | RMS difference from the previous render, as a fraction. The panel uses it to report a change that had no audible effect. |

## 8. The Sample Composition

`composition.py` is organized in the order the piece is made:

1. **Form and harmony.** `SECTIONS` and `PROG` build one chord `Timeline`: intro, verse, chorus, bridge, then two choruses and the outro up a whole step. That makes 46 bars at 150 BPM, A minor to B minor.
2. **Notes.** `build_events` writes every part from that timeline. Notes are trimmed at chord changes, the violins are `harmonize_line`, the pads, choir and horns are `voice_lead`, the flute descant minimizes clashes, and the drums are tuned to the key. `audit_events` refuses to render if any note leaves the harmony.
3. **Sound.** Each part is rendered to a mono stem with `pq.Score` and its instrument.
4. **The hall.** `MIX` places 15 stems in a 20 × 16 m room with an FDN reverb (T60 3.5 s) and a ping-pong delay. `GAIN_BARS` automates each stem's level by bar. A granular string cloud spirals in during the bridge, and three noise risers fly across the front.
5. **Master.** `MASTER` is applied with `mastering.master`, and `check_submission` verifies the file's format.

`showcase.py` reads these same tables to build the panel's Full composition scene (19 sources). A test confirms that it matches `composition.build_scene()`. The panel therefore needs `composition.py` next to `app.py` in `src/`. If it can't be imported, the panel simply leaves the composition and its instrument cards out.

## 9. Testing

```bash
python src/tests.py      # or: pytest src/tests.py
```

| Area | What is checked |
|---|---|
| DSP | Block-based `feedback_delay` and `one_pole` match sample-by-sample loops. All-pass magnitude is flat. Fractional delay is exact at integer and half-sample delays. Ping-pong alternates and stays exact with time-varying feedback. |
| Physics | ITD matches head width / c. A fly-by shifts pitch up then down, and Doppler 0 removes the shift. FDN decay matches T60, and damping shortens the tail. |
| Synthesis | Karplus–Strong within 3 cents from A2 to C7. Instruments in tune. Vibrato is zero-mean. Tuned percussion. Granular rate, pitch, position, level and repeatability. |
| Music | Chord and harmony helpers. Every composition part follows the chords. Smooth harmony line. Voice leading moves little. Registers are not shrill. |
| Automation | Curve interpolation and validation. Gain, send, position and Doppler automation. Time-varying echo feedback and its tail. Constant curves equal fixed values. |
| Scheduling | Clip cleaning and the Score. Silence between clips and resumption. `timeline.js` agrees with `schedule.py` (run under Node). |
| Panel | Presets build and render. Invalid input is clamped. Preset expansion matches the browser. The Full composition equals `composition.py`. Previews render, are cached, and are served with Range support. |
| Performance | 20 s of FDN reverb, fractional-delay read and one-pole filtering stays within a 10 s budget |

## 10. Design Decisions

- **Exact block processing instead of per-sample Python loops.** Recurrences are vectorized without approximation, and checked against the textbook loops.
- **Doppler as a separate common-mode delay term.** Pitch bend can be removed or exaggerated without losing ITD, so pitched instruments can move without going out of tune.
- **One Score for audio and display.** The renderer and the timeline read the same `pq.Score`, so they cannot disagree.
- **Harmony by construction, then audit.** Parts are generated from the chord timeline and then verified, so nothing drifts out of tune.
- **Energy-calibrated reverb level.** Changing the decay time doesn't change the reverb's loudness.
- **Server-side validation.** Every browser value is clamped before reaching the DSP code.
- **Fingerprinted previews.** Previews are instant, and are never out of date.
- **Backend and frontend separated.** All DSP is in Python, and the browser only edits state and draws.

## 11. Development and Usage

```bash
pip install -r requirements.txt     # Linux also needs: apt-get install libportaudio2
python src/app.py                   # web panel
python src/demo.py                  # demo renders -> src/renders/
python src/composition.py --out sample-composition/composition.wav
python src/prerender.py             # card previews -> src/previews/
python src/tests.py                 # tests
```

Deployment uses the `Dockerfile` (Python 3.12-slim with `libportaudio2`, running `python src/app.py`).

## 12. AI-Assisted Development

AI tools were used as development aids throughout the project, including for:

- exploring DSP implementation approaches
- debugging and troubleshooting
- reviewing code organization
- improving documentation and explanations
- refining the browser interface
- investigating performance and implementation trade-offs

The resulting implementation was tested and reviewed as part of the development process.

## 13. Project Structure

```text
echo-spatial-audio/
├── .gitattributes
├── .gitignore
├── Dockerfile
├── README.md
├── TECHNICAL.md
├── requirements.txt
├── sample-composition/
│   ├── COMPOSITION.md
│   └── composition.wav
└── src/
    ├── app.py
    ├── composition.py
    ├── demo.py
    ├── prerender.py
    ├── tests.py
    ├── echo/
    │   ├── __init__.py  automation.py  clips.py  dsp.py  engine.py
    │   ├── granular.py  instruments.py  mastering.py  previews.py
    │   ├── schedule.py  showcase.py  sources.py  spatial.py  theory.py  webui.py
    │   └── web/
    │       ├── index.html  style.css
    │       └── js/  app.js  audio.js  automation.js  controls.js  preview.js
    │                scene.js  scheduler.js  setup.js  state.js  timeline.js
    ├── renders/     1_doppler_flyby.wav … 5_automation.wav
    └── previews/    scene_*-<hash>.wav, sound_*-<hash>.wav (21 files)
```

## 14. References

The project draws on established techniques:

- Karplus–Strong plucked-string synthesis
- Schroeder reverberation (parallel combs and series all-pass filters)
- Feedback delay networks with Hadamard feedback matrices
- Image-source modeling of early reflections
- Interaural time differences, head shadow and binaural spatialization
- Doppler shift through time-varying delay
- Granular synthesis (windowed overlap-add)
- Viterbi search for harmonization, and voice leading
