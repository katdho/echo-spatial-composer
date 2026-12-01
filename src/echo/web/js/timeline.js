/* timeline.js: The arrangement model, with no DOM and no imports, so it can be tested on its own.

A sound's `clips` say when it is audible:
  s.clips = [{ start, end, offset }, ...]     seconds, sorted, never overlapping
`offset` is how far into the sound the clip starts. Cutting a clip in two gives the second half an
offset, so the sound carries on where it was, as a cut does in a sequencer.

A sound with no `clips` plays from its Start Time to the end of the scene. That is the same as one
clip, so every function here treats the two alike and only writes `s.clips` when you edit.

While a sound has clips, `s.start` is kept equal to its first clip's start (syncStart), so
everything that already reads Start Time (the slider, fly-bys) still agrees with the arrangement.
echo/schedule.py does the same sums on the server; tests.py checks the two agree. */

export const MIN_CLIP = 0.25;       // shortest clip you can make, in seconds
export const DEFAULT_CLIP = 4;      // length of a new clip when there is room
const EPS = 1e-6;

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const r3 = v => Math.round(v * 1000) / 1000;

export const isOn = s => s.enabled !== false;
const hasClips = s => Array.isArray(s.clips);

/* The clips a sound has, or the one it implicitly has. Read-only: it is not stored on `s`. */
export function clipsOf(s, length) {
  if (hasClips(s)) return s.clips;
  return s.start < length ? [{ start: s.start, end: length, offset: 0 }] : [];
}

/* Is this sound audible at time t? A switched-off sound never is. */
export function activeAt(s, t, length) {
  return isOn(s) && clipsOf(s, length).some(c => t >= c.start - EPS && t < Math.min(c.end, length) - EPS);
}

/* Store the implicit clip on the sound (before the first edit) and return the list. */
export function ensureClips(s, length) {
  if (!hasClips(s)) s.clips = clipsOf(s, length).map(c => ({ ...c }));
  return s.clips;
}

export function syncStart(s) {
  if (hasClips(s) && s.clips.length) s.start = r3(Math.min(...s.clips.map(c => c.start)));
}

/* Start Time slider: with clips it moves them all together, so the arrangement keeps its shape. */
export function setStart(s, v) {
  if (hasClips(s) && s.clips.length) {
    const d = v - Math.min(...s.clips.map(c => c.start));
    for (const c of s.clips) { c.start = r3(c.start + d); c.end = r3(c.end + d); }
  }
  s.start = v;
}

/* The Length slider moved: clips that ran to the end of the scene still do. */
export function followLength(sources, oldLen, newLen) {
  for (const s of sources) {
    if (!hasClips(s)) continue;
    for (const c of s.clips) if (c.end >= oldLen - EPS) c.end = r3(Math.max(newLen, c.start + MIN_CLIP));
  }
}

/* Add a clip at or after time `at`, in the first gap with room. Returns its index, or -1. */
export function addClip(s, at, length) {
  const cl = ensureClips(s, length);
  let a = clamp(at, 0, Math.max(0, length - MIN_CLIP));
  for (const c of cl) {                       // sorted: walk forward past clips in the way
    if (a < c.start - MIN_CLIP + EPS) break;  // room before this one
    if (a < c.end) a = c.end;
  }
  if (length - a < MIN_CLIP - EPS) return -1;
  const next = cl.find(c => c.start >= a - EPS);
  const b = Math.min(a + DEFAULT_CLIP, next ? next.start : length, length);
  if (b - a < MIN_CLIP - EPS) return -1;
  cl.push({ start: r3(a), end: r3(b), offset: 0 });
  cl.sort((p, q) => p.start - q.start);
  syncStart(s);
  return cl.findIndex(c => c.start === r3(a));
}

export function removeClip(s, i, length) {
  const cl = ensureClips(s, length);
  if (i < 0 || i >= cl.length) return false;
  cl.splice(i, 1);
  syncStart(s);
  return true;
}

/* Can clip i be cut at time t? Both halves must be at least MIN_CLIP long. */
export function canCut(s, i, t, length) {
  const c = clipsOf(s, length)[i];
  return !!c && t - c.start >= MIN_CLIP - EPS && c.end - t >= MIN_CLIP - EPS;
}

/* Split clip i at time t. The second half carries on where the first leaves off. */
export function cutAt(s, i, t, length) {
  if (!canCut(s, i, t, length)) return false;
  const cl = ensureClips(s, length);
  const c = cl[i];
  cl.splice(i + 1, 0, { start: r3(t), end: c.end, offset: r3(c.offset + (t - c.start)) });
  c.end = r3(t);
  return true;
}

/* The clip of `s` that contains time t, or -1. */
export function clipIndexAt(s, t, length) {
  return clipsOf(s, length).findIndex(c => t >= c.start - EPS && t < c.end - EPS);
}

/* Move clip i so it starts at `start`, keeping its length and staying clear of its neighbours. */
export function moveClip(s, i, start, length) {
  const cl = s.clips, c = cl[i], dur = c.end - c.start;
  const lo = i > 0 ? cl[i - 1].end : 0;
  const hi = (i < cl.length - 1 ? cl[i + 1].start : length) - dur;
  c.start = r3(clamp(start, lo, Math.max(lo, hi)));
  c.end = r3(c.start + dur);
  syncStart(s);
}

/* Drag one edge of clip i to time t. Trimming the left edge moves where the sound starts from,
   so what you hear stays in place; a clip cannot start before the beginning of its sound. */
export function resizeClip(s, i, edge, t, length) {
  const cl = s.clips, c = cl[i];
  if (edge === "r") {
    const lo = c.start + MIN_CLIP, hi = i < cl.length - 1 ? cl[i + 1].start : length;
    c.end = r3(clamp(t, lo, Math.max(lo, hi)));
  } else {
    const lo = Math.max(i > 0 ? cl[i - 1].end : 0, c.start - c.offset), hi = c.end - MIN_CLIP;
    const ns = clamp(t, lo, Math.max(lo, hi));
    c.offset = r3(Math.max(0, c.offset + (ns - c.start)));
    c.start = r3(ns);
  }
  syncStart(s);
}

/* The stretches of the scene by how many sounds play at once:
   [{ start, end, idx: [source indexes] }], neighbouring stretches with the same sounds joined.
   `min` 2 gives only the overlaps; 1 gives everything that is playing. */
export function overlaps(sources, length, min = 2) {
  const plays = [];
  sources.forEach((s, i) => {
    if (!isOn(s)) return;
    for (const c of clipsOf(s, length)) {
      const a = Math.max(c.start, 0), b = Math.min(c.end, length);
      if (b - a >= 0.02) plays.push({ i, a, b });
    }
  });
  const edges = [...new Set(plays.flatMap(p => [p.a, p.b]))].sort((x, y) => x - y);
  const out = [];
  for (let k = 0; k + 1 < edges.length; k++) {
    const a = edges[k], b = edges[k + 1], mid = (a + b) / 2;
    const idx = [...new Set(plays.filter(p => p.a <= mid && mid < p.b).map(p => p.i))];
    if (idx.length < min) continue;
    const last = out[out.length - 1];
    if (last && last.end === a && last.idx.length === idx.length && last.idx.every((v, j) => v === idx[j])) last.end = b;
    else out.push({ start: a, end: b, idx });
  }
  return out;
}
