/* preview.js: previews on the setup screen.

Two things share one audio element, so only one thing plays at a time (and starting the
studio's player pauses it):

  1. The Preview button on every card. The audio was rendered by the server before the page
     opened (previews.py), and prefetch() downloads all of it as soon as the page loads, so
     pressing Preview starts immediately. The same button pauses and resumes.
  2. "Preview sounds" in the bottom bar: renders the sounds you have chosen (a mix nobody could
     have prepared) through /api/render and plays it. The last few are kept, so playing the same
     mix again is instant.

The bottom-bar player (play, scrubber, time) follows whichever one is loaded. */

import { $, stripDef } from "./state.js";
import { audio as studio } from "./audio.js";

const pv = new Audio();
const cache = new Map();            // "Preview sounds" request body -> blob URL
const KEEP = 4;
const ready = new Map();            // card preview id -> blob URL, filled by prefetch()
const buttons = new Set();          // every card Preview button on the page: { el, id, seconds }
let current = null;                 // what is loaded: { id, label }; id is "mix" for "Preview sounds"
let loading = false;                // loaded, but not playing yet
let busy = false;                   // a mix is rendering
let hooked = false;

const fmtT = s => { s = Math.max(0, s || 0); return Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0"); };
const ICO_PLAY = '<path d="M3 1.5v11l9-5.5z" fill="currentColor"/>';
const ICO_PAUSE = '<path d="M2.5 1.5h3v11h-3zM8.5 1.5h3v11h-3z" fill="currentColor"/>';

/* lazily: audio.js may still be loading when this module runs */
function hook() {
  if (hooked) return;
  studio.addEventListener("play", () => pv.pause());
  hooked = true;
}

/* ------------------------------------------------------------------ painting */
function paintButton(b) {
  const mine = !!current && current.id === b.id && !!pv.getAttribute("src");
  const playing = mine && !pv.paused;
  const wait = mine && loading && !pv.paused;
  const dur = mine ? (pv.duration || b.seconds || 0) : 0;
  b.el.classList.toggle("playing", playing && !wait);
  b.el.classList.toggle("loading", wait);
  b.el.setAttribute("aria-pressed", playing ? "true" : "false");
  b.el.style.setProperty("--pct", mine && dur ? (pv.currentTime / dur * 100) + "%" : "0%");
  b.el.querySelector("svg").innerHTML = playing && !wait ? ICO_PAUSE : ICO_PLAY;
  b.el.querySelector(".lbl").textContent = wait ? "Loading…" : playing ? "Pause" : "Preview";
  b.el.querySelector(".dur").textContent = mine && dur && (playing || pv.currentTime > 0) ? fmtT(pv.currentTime) : (b.seconds ? fmtT(b.seconds) : "");
  b.el.title = playing ? `Pause ${b.name}` : `Hear ${b.name}`;
}

function paint() {
  const ok = !!pv.getAttribute("src");
  const dur = ok ? (pv.duration || 0) : 0;
  $("#mini").hidden = !ok && !busy;
  $("#mini-play").disabled = !ok || busy;
  $("#mini-scrub").disabled = !ok || busy;
  $("#mini-time").textContent = ok ? `${fmtT(pv.currentTime)} / ${fmtT(dur)}` : "";
  const sc = $("#mini-scrub");
  if (ok && dur) {
    sc.max = dur;
    if (document.activeElement !== sc) sc.value = pv.currentTime;
    sc.style.setProperty("--pct", (pv.currentTime / dur * 100) + "%");
  }
  $("#mini-ico").innerHTML = pv.paused ? ICO_PLAY : ICO_PAUSE;
  $("#mini-play").setAttribute("aria-label", pv.paused ? "Play preview" : "Pause preview");
  for (const b of buttons) b.el.isConnected ? paintButton(b) : buttons.delete(b);
}

function setBusy(b) {
  busy = b;
  const btn = $("#btn-preview");
  btn.disabled = b || btn.dataset.empty === "1";
  paint();
}

export function stopPreview() { pv.pause(); }

/* ------------------------------------------------------------------ the Preview button on a card */

/* A button for the card of sound/scene `id`. `info` is { url, seconds? } from the catalog.
   Pressing it plays that audio, or pauses/resumes it if it is the one already loaded. */
export function previewButton(id, info, name) {
  const el = document.createElement("button");
  el.type = "button";
  el.className = "card-play";
  el.innerHTML = '<svg width="12" height="12" viewBox="0 0 14 14" aria-hidden="true"></svg><span class="lbl">Preview</span><span class="dur"></span>';
  const b = { el, id, seconds: info.seconds || 0, name };
  buttons.add(b);
  el.addEventListener("click", () => {
    hook();
    if (current && current.id === id && pv.getAttribute("src")) {         // this one is loaded: pause / resume
      pv.paused ? pv.play().catch(() => {}) : pv.pause();
      return;
    }
    studio.pause();
    pv.pause();
    current = { id, label: name };
    loading = true;
    $("#mini-label").textContent = name;
    $("#mini-status").textContent = "";
    pv.src = ready.get(id) || info.url;       // the prefetched copy if we have it, else straight from the server
    pv.currentTime = 0;
    paint();
    pv.play().catch(() => { loading = false; paint(); });
  });
  paintButton(b);
  return el;
}

/* Download every preview now, a few at a time, so that pressing Preview never waits on the network.
   `items` is [{ id, url }], most useful first. */
export async function prefetch(items) {
  const todo = items.filter(i => !ready.has(i.id));
  const worker = async () => {
    for (let it; (it = todo.shift());) {
      try {
        const r = await fetch(it.url);
        if (r.ok) ready.set(it.id, URL.createObjectURL(await r.blob()));
      } catch (e) { /* not fatal: the button falls back to the server's URL */ }
    }
  };
  await Promise.all([worker(), worker(), worker()]);
}

/* ------------------------------------------------------------------ "Preview sounds": render the chosen mix */

/* Render `state` (a scene object) and play it. `label` is shown beside the player. */
export async function preview(state, label) {
  if (busy) return;
  const body = JSON.stringify(state, stripDef);
  const status = $("#mini-status");
  hook();
  studio.pause();
  pv.pause();
  current = { id: "mix", label };
  loading = false;
  $("#mini-label").textContent = label;
  status.className = "";
  let url = cache.get(body);
  if (!url) {
    setBusy(true);
    const t0 = performance.now();
    const tick = () => status.textContent = `Rendering… ${((performance.now() - t0) / 1000).toFixed(0)} s`;
    tick();
    const timer = setInterval(tick, 500);
    try {
      const r = await fetch("/api/render", { method: "POST", body });
      if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.error || `Server error ${r.status}`); }
      url = URL.createObjectURL(await r.blob());
      cache.set(body, url);
      while (cache.size > KEEP) { const [k, u] = cache.entries().next().value; URL.revokeObjectURL(u); cache.delete(k); }
    } catch (err) {
      status.textContent = err.message === "Failed to fetch" ? "Lost contact with ECHO. Check that python app.py is still running." : err.message;
      status.className = "err";
      return;
    } finally {
      clearInterval(timer);
      setBusy(false);
    }
  }
  status.textContent = "";
  pv.src = url;
  pv.currentTime = 0;
  paint();
  pv.play().catch(() => { status.textContent = "Ready. Press play to listen."; });
}

/* ------------------------------------------------------------------ the audio element's events */
pv.addEventListener("timeupdate", paint);
pv.addEventListener("loadedmetadata", paint);
pv.addEventListener("play", paint);
pv.addEventListener("playing", () => { loading = false; paint(); });
pv.addEventListener("waiting", () => { loading = true; paint(); });
pv.addEventListener("pause", () => { loading = false; paint(); });
pv.addEventListener("ended", () => { pv.currentTime = 0; loading = false; paint(); });
pv.addEventListener("error", () => {
  if (!pv.getAttribute("src")) return;
  loading = false;
  const status = $("#mini-status");
  status.textContent = "Couldn't load that preview. Check that python app.py is still running.";
  status.className = "err";
  paint();
});
$("#mini-play").addEventListener("click", () => pv.paused ? pv.play() : pv.pause());
$("#mini-scrub").addEventListener("input", e => pv.currentTime = +e.target.value);
