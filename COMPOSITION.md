# Computer Music Composition

## Title

**Replace this line with the title of your composition, exactly as it should appear in the concert program.**

## Program notes

**Program notes for your composition, printed in the concert program and read by your classmates during the concert. Maximum 200 words.**

Tell the audience what to listen for. A good set of program notes says something about what the piece is _about_ (an image, a story, a process, a question) and something about _how it was made_ (the techniques, your creative tool, any recorded sounds). Keep it short, avoid jargon where you can, and write for a curious listener rather than a grader.

## Motivation

**A short paragraph describing your inspirations, motivations, and goals for the composition.** What were you trying to achieve, musically or technically? What pieces, artists, or ideas influenced you?

## Computer music techniques

**A numbered list with one entry per computer music technique you used.** Use at least 4 techniques. For each technique, state (1) its name, (2) where it lives in your code (file and function), (3) where it can be heard in the piece (timestamps), and (4) a brief description of how it works in your implementation. After the list, add one sentence saying where your code uses a `pq.Score`. Example:

1. **FM synthesis** — `src/instruments.py`, `fm_bell()`. Heard throughout the opening (0:00–0:35). Each bell note is a 2-operator FM voice with an inharmonic 1:1.41 carrier-to-modulator ratio; the index of modulation decays with an exponential envelope so the attack is bright and the tail is nearly sinusoidal.
1. **Markov chain melody generation** — `src/score.py`, `markov_melody()`. Generates the lead line from 0:35 to 1:20. I trained a first-order transition table on the pitches of a folk tune and sampled 64 notes from it, with durations drawn from a separate rhythm table.

`pq.Score`: `markov_melody()` in `src/score.py` returns a `pq.Score`, which I render with `fm_bell()` as the instrument.

## Creative tool

**(15-322 only) Explain how your Assignment 9 creative tool is used in your composition.** 15-622 students should write "Not applicable (15-622)." Include: the name of your tool and what it does (one or two sentences), where it can be heard in the piece (timestamps), exactly how you used it to synthesize or modify sound (inputs, parameter settings, live performance, etc.), and any changes or improvements you made to the tool since submitting Assignment 9.

## Mixing

**A few sentences describing how you mixed and mastered your piece.** E.g., how you balanced parts, controlled amplitude over time, panned sources, avoided clipping, and normalized the final file. If any clipping, clicks, or silences are intentional, say so here.

## Code execution instructions

**Basic instructions for reproducing the code-generated parts of your composition.**

If your `src/` directory is simple, this could be as simple as:

Run `python composition.py`, which writes the four stems to `stems/` and the Python-only mix to `composition_python.wav`.

If your `src/` directory is more complicated (multiple scripts, other languages, real-time tools), this could get arbitrarily sophisticated:

```sh
pip install some-obscure-dependency
python render_bells.py          # writes stems/bells.wav
python render_melody.py         # writes stems/melody.wav
cd smear && cmake -B build && cmake --build build   # builds my A9 tool
```

## AI Workflow

**A few sentences describing your human-AI interaction workflow for completing the composition**. Mention any LLMs/AI tools you used. If you did not use AI at all, write "Not applicable, completed manually". An acceptable example:

I iterated with Claude via Claude Code to write the rendering code for this piece. I designed the form of the piece and chose every technique myself, then asked Claude to help me implement the Markov chain and to debug my FM instrument when it started aliasing. I reviewed all of the code and made all of the musical decisions, including the mix.

## Other tools

**A few sentences describing your usage of any tools _besides_ code and AI** that you used to produce `composition.wav` or your visual. Example:

I exported my stems from Python and arranged and mixed them in Reaper, where I added EQ and a limiter on the master bus. I made my slide in Keynote.

## Citations

**A list of _any_ external resources your composition incorporated or referenced**. E.g., audio samples, MIDI files, melodies/chord progressions, images used in your visual, online tutorials. Example:

- `src/samples/859691.wav`: Audio file from FreeSound. Empty Radio Static by Windowsgamer23D -- https://freesound.org/s/859691/ -- License: Creative Commons 0
- The chord progression in the second section is adapted from _Kate Bush - Running Up That Hill_ via [TheoryTab](https://www.hooktheory.com/theorytab/view/kate-bush/running-up-that-hill)
- Background image of my slide: photo by Jane Doe on Unsplash -- https://unsplash.com/photos/example

## Additional comments for the instructor or TAs

**Anything else you would like the graders to know.** Can be left blank.

## Sharing

Your composition and visual will be played in class during Week 14. We would also like to post some of the compositions on the course website afterwards. **Include and complete the following survey to specify your preferences**:

I give permission for my _composition and visual_ to be posted on the course website after the concert [Y/n]:

I would like my composition to be attributed in the concert program to the following name (e.g., your real name, an artist moniker, or "Anonymous"):
