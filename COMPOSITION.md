# Computer Music Composition

## Title

Ascension

## Program notes

A short fantasy-anime-style overture for an imaginary orchestra and rock band, played inside a virtual stone hall. A quiet harp arpeggio opens in A minor. A violin-like melody enters over a pulsing bass, and then the full band (strings, horns, choir, distorted guitars, tuned drums) arrives in the first chorus.

Listen for the bridge (about 0:32). The orchestra drops away and a cloud of tiny sound grains, cut from a synthesized string chord, spirals in from far away toward your head while a noise riser swells. The music then returns in B minor, a step higher, for two bigger choruses. It builds to a final full-orchestra chord that is left to ring out in the room.

Nothing here is a recording. Every instrument is synthesized from sine waves, noise and simulated plucked strings. A small "virtual hall" places each instrument in space: some stay still, some slowly circle the listener, and the granular cloud flies in. Headphones are recommended.

## Motivation

One of my favorite composers/arrangers is Yasuharu Takanashi (the one behind many famous anime soundtracks ie. Naruto Shippuden, Fairy Tail, Sailor Moon Crystal, Log Horizon, Shiki, Hell Girl, and Record of Ragnarok)  I wanted to write the kind of big, emotional fantasy-anime theme where a simple melody keeps climbing and the arrangement keeps getting bigger, but build it entirely from code. My technical goal was to make a many-part arrangement (strings, brass, flute, harp, choir, guitars, percussion) from scratch in Python. I also wanted to use the spatial-audio instrument I built for Assignment 9 as the "concert hall" the piece is played in, so it is a real musical use of that tool and not just a demo. Musically, I focused on making every part agree harmonically: all pitched parts are generated from one shared chord timeline, so nothing drifts out of tune. 

## Computer music techniques

Timestamps assume 150 BPM, so one bar is 1.6 s. Intro 0:00-0:06, verse 0:06-0:19, chorus 1 0:19-0:32, bridge 0:32-0:38, chorus 2 (B minor) 0:38-0:51, chorus 3 0:51-1:04, outro 1:04-1:14, final chord rings to the end (about 1:18).

1. **Additive synthesis (band-limited sawtooth with detuned unison and vibrato)** — `echo/instruments.py`: `saw()`, `lead()`, `violin()`, `horn()`, `cello()`, `pad_chord()`, `spiccato()`. Heard throughout: lead melody from the verse (0:06), violins from chorus 1 (0:19), horns on chorus stabs and the finale, string pad and cello under everything, tremolo strings in the bridge (0:32-0:38). `saw()` sums sine harmonics up to a cutoff (so there is no aliasing) with a zero-mean vibrato on the phase. Each instrument layers two or three copies detuned by a few cents, then applies a one-pole low-pass filter and an ADSR envelope tuned to that instrument's attack and brightness.
1. **Karplus-Strong plucked-string physical model** — `echo/dsp.py`: `pluck()`; used by `echo/sources.py`: `pluck_line()` (harp, via `pluck_stem()` in `composition.py`) and `echo/instruments.py`: `guitar()`. Harp arpeggio in the intro (0:00-0:06), short rising flourishes at the end of each chorus phrase and in the outro, and a long descending harp run on the final chord (1:10). Guitar chugs under the verse and plays power-chord riffs in the choruses and outro. A burst of noise excites a feedback delay line, and a damping filter in the loop darkens the decay. I sub-sample-tune each note so it lands on pitch, and a pick-position comb filter shapes the tone.
1. **Waveshaping distortion** — `echo/instruments.py`: `guitar()`, using `echo/dsp.py`: `soft_clip()`. Heard in the guitars from the verse (0:06, quiet palm-muted chug) through the choruses and outro. The plucked chord goes through tanh saturation (drive 6-8), then a low-pass "cabinet" filter and a high-pass filter to remove fizz and mud. The two guitars are rendered with different random seeds and panned left and right so they sound double-tracked.
1. **Formant (vowel) filtering** — `echo/instruments.py`: `choir()`. Heard from chorus 2 (0:38) to the end. Five detuned sawtooths plus a little breath noise are filtered in the frequency domain by three Gaussian-shaped resonances near 800, 1150 and 2800 Hz, which makes them sound like an "ah" vowel.
1. **Tuned synthesized percussion** — `echo/instruments.py`: `kick()`, `tom()`, `impact()`, `snare()`, `hat()`, `crash()`, `drum_hit()`. Heard in the verse backbeat, the chorus drums and double-kick, tom runs at the ends of choruses and in the outro, and the giant impact on the finale downbeat (1:10). Kick, tom and impact are sine oscillators with an exponentially falling pitch. Their resting pitch is set to the tonic or to the sounding chord's tones, so the drums are in key. Snares, hats and cymbals are shaped noise.
1. **Filtered-noise risers** — `echo/instruments.py`: `riser()`. Heard at 0:03-0:06 (intro), 0:32-0:38 (bridge) and 1:07-1:10 (before the finale). White noise goes through a low-pass filter whose cutoff rises exponentially, with a growing amplitude envelope. Each riser also uses a `Flyby` motion that sweeps it from left to right across the stereo field.
1. **Granular synthesis** — `echo/granular.py`: `granulate()` and `grain_cloud()`, called in `build_scene()` in `composition.py`. Heard in the bridge (0:32-0:38). Grains are cut from a synthesized string source containing the bridge's chords (F, G, F, E), Hann-windowed and overlap-added. Over the four bars, grain length shrinks from 140 ms to 38 ms and density grows from 8 to 95 grains per second. The read position jumps at each barline so the cloud plays the chord that matches the harmony. Grains are pitched at -12, 0, 0 or +12 semitones, and 15% are reversed.
1. **Binaural spatialization, room simulation and reverb** — `echo/spatial.py`: `propagate()`, `Room`, motions `Static`, `Orbit`, `Flyby`; `echo/engine.py`: `Echo.render()`; `echo/dsp.py`: `fractional_delay()`, `fdn_reverb()`, `ping_pong()`. Heard throughout. Each source reaches each ear through its own fractional delay (interaural time difference), a distance-based gain, and a distance and head-shadow low-pass filter. First-order wall reflections come from the image-source method in a 20 m x 16 m room. A 3.5 s feedback-delay-network reverb and a ping-pong echo timed at a dotted eighth note complete the hall. Doppler is turned off for pitched instruments so that moving sources never bend their pitch.
1. **Keyframe parameter automation** — `echo/automation.py`: `Curve`, `PolarPath`; used in `build_scene()` in `composition.py`. Heard as the overall dynamics. Gain curves for the lead, pad, horns, harmony, cello, guitars, choir, ostinato and tremolo strings make the arrangement swell and recede. The lead steps back as the orchestra fills in. A reverb-send curve opens the lead into the hall at the end. In the bridge, a `PolarPath` brings the granular cloud from 14 m to 3 m while it rotates around the listener (0:32-0:38).
1. **Rule-based harmony, voice leading and automatic harmonization** — `echo/theory.py`: `Chord`, `Key`, `Timeline`, `voice_lead()`, `harmonize_line()`, `audit()`; used in `build_events()` and `audit_events()` in `composition.py`. Heard throughout. The progression (Am-F-C-G, and so on, modulating from A minor to B minor at 0:38) is written once as a timeline. The violin harmony line, flute answers, horn stabs, choir, pad, bass, harp and tuned drums are all derived from it. The harmony is voice-led to move as little as possible between chords. A checking function audits every part against the chord timeline before rendering and refuses to render if any note falls outside the harmony.
1. **Mastering (soft clipping, filtering, normalization)** — `echo/mastering.py`: `master()`. Applied to the whole mix (see Mixing).

`pq.Score`: `render_stem()` in `composition.py` builds a `pq.Score` from each part's event list (lead, harmony, flute, horns, cello, pad, bass, drums, guitars, choir, ostinato, tremolo) and renders it with the matching instrument function, and `pluck_line()` in `echo/sources.py` does the same for the harp.

## Creative tool

**ECHO** is my Assignment 9 creative tool: a spatial-audio instrument built on pyquist. It places mono sources in a virtual room around a listener and renders them as binaural stereo with distance, head-shadow and Doppler cues, wall reflections, a feedback-delay-network reverb and a ping-pong delay. It has a browser control panel and a Python API.

In the composition, ECHO is the "hall" that the entire piece is rendered through, from 0:00 to the end. `build_scene()` in `composition.py` creates one `Echo` with a 20 m x 16 m room (absorption 0.3), a 3.5 s FDN reverb (damping 0.42, -8.5 dB return) and a ping-pong delay at 0.75 beats (feedback 0.28, -19 dB). Every part is added as a source with its own position, reverb send and gain. The lead and drums are static in front of the listener, the guitars sit hard left and right (5 m), horns sit slightly left, and the strings, harp, choir, flute and harmony circle the listener on `Orbit` paths of different radii and speeds. Doppler is set to 0 so that moving instruments do not change pitch. The granular cloud in the bridge (0:32-0:38) uses a `PolarPath` that moves it from 14 m away to 3 m while it rotates 360 degrees around the listener. The three risers (0:03, 0:32, 1:07) use `Flyby` paths that sweep across the stereo field. ECHO's reverb send and gain are driven by keyframe curves rather than baked into the audio.

Changes since Assignment 9: I added keyframe automation (`Curve`, `KeyframePath`, `PolarPath` in `echo/automation.py`, applied in `engine.py` per sample), a granular synthesis module (`echo/granular.py`), a chord-aware harmony module (`echo/theory.py`), orchestral instruments and percussion (`echo/instruments.py`), a mastering module (`echo/mastering.py`), and a `pq.Score` based scheduler for plucked lines (`sources.pluck_line()`). [Check this list against what you actually submitted in Assignment 9 and edit it.]

## Mixing

Each part is balanced by its own gain (about -11 to -3.5 dB) and reverb send in ECHO. Drums and bass have little reverb for punch, while strings, choir and flute have a lot for depth. Automation curves bring parts in and out over time: the melody gets quieter as the orchestra grows, and the pad, horns, choir and harmony all swell toward the finale. Parts are separated in space. The lead, drums and bass are centered, the doubled guitars are hard left and right, and the strings and choir orbit slowly. Chord tones are voice-led to avoid clashes between parts. The mix goes through `mastering.master()`: normalize, tanh soft clipping (drive 1.6), a gentle 9 kHz two-pole low-pass to tame digital harshness, a 50 ms fade-in, a 2 s fade-out, and a final normalization to -1.0 dBFS. The final file is 44.1 kHz, 16-bit stereo, 77.9 s, peaks at -1.0 dBFS, and has no clipping or intentional silences. The only deliberately long quiet moment is the reverb tail after the final chord.

## Code execution instructions

Requires Python 3 with `numpy`, `soundfile` and `pyquist` installed.

Run `python composition.py` from the project folder. It audits every part against the chord timeline, renders the full scene through ECHO, masters it, writes `composition.wav`, and prints a submission check (stereo, sample rate, bit depth, peak level, duration, no long silences). Rendering takes a little while because of the reverb and spatial processing.

To use your own sound for the bridge's granular cloud instead of the generated strings, run `python composition.py --source my_sound.wav`. To write to a different file, add `--out my_mix.wav`.

Optional: `python demo.py` renders the five ECHO demo scenes to `renders/`, and `python app.py` launches ECHO's browser control panel.

## AI Workflow

I used Claude to help me build and iterate on the code for this piece and for ECHO, and to help me write up this document. [Edit this to say what you did yourself and what Claude did, for example: "I designed the form, chose the techniques and made the musical decisions; Claude helped me implement X and debug Y; I reviewed all of the code and listened to and approved every revision."]

## Other tools

[Edit if needed. Based on the code, everything was produced in Python and no DAW or other audio software was used.] No other audio tools were used. All sound was rendered by the Python code and ECHO, and the final `composition.wav` is written directly by `composition.py`. [Add which tool you used to make your visual/slide.]

## Citations

- No audio samples, MIDI files or recordings are used. All sound is synthesized in code.
- The Karplus-Strong plucked-string algorithm: Karplus, K. and Strong, A., "Digital Synthesis of Plucked-String and Drum Timbres," Computer Music Journal 7(2), 1983.
- Feedback delay network reverb (Hadamard-matrix FDN) and the image-source method for room reflections: standard published techniques. [Add the specific course notes or papers you followed.]
- [Add any melodies, chord progressions, tutorials or visual assets that you borrowed or adapted. The progression Am-F-C-G and its relatives are very common and need no citation, but if the melody or structure was modeled on a particular piece, name it here.]

## Additional comments for the instructor or TAs

ECHO (my Assignment 9 creative tool) lives in `echo/`, and `composition.py` imports it directly, so the full tool is included in the zip. `tests.py` has the test suite for it.

## Sharing

Your composition and visual will be played in class during Week 14. We would also like to post some of the compositions on the course website afterwards. **Include and complete the following survey to specify your preferences**:

I give permission for my _composition and visual_ to be posted on the course website after the concert [Y/n]: Yes

I would like my composition to be attributed in the concert program to the following name (e.g., your real name, an artist moniker, or "Anonymous"): Katia Ho

tar -a -c -f src2.zip --exclude="src/renders" --exclude="src/previews" --exclude="*/__pycache__" src
