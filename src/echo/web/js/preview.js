/* preview.js: the small player on the setup screen.
Renders a scene through /api/render and plays it without leaving step 1, so you can hear
your "Build your own" sounds, or the finished composition, before opening the studio.
It has its own audio element, separate from the studio's; starting one pauses the other.
Finished previews are kept (the last few), so playing the same thing again is instant. */

import { $, stripDef } from "./state.js";
import { audio as studio } from "./audio.js";

const pv = new Audio();
const cache = new Map();            // request body -> blob URL
const KEEP = 4;
let busy = false;
let hooked = false;

const fmtT = s => { s = Math.max(0, s || 0); return Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0"); };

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
  $("#mini-ico").innerHTML = pv.paused ? '<path d="M3 1.5v11l9-5.5z" fill="currentColor"/>' : '<path d="M2.5 1.5h3v11h-3zM8.5 1.5h3v11h-3z" fill="currentColor"/>';
  $("#mini-play").setAttribute("aria-label", pv.paused ? "Play preview" : "Pause preview");
}

function setBusy(b) {
  busy = b;
  document.querySelectorAll("#btn-preview, .preview-btn").forEach(x => x.disabled = b || x.dataset.empty === "1");
  paint();
}

export function stopPreview() { pv.pause(); }

/* Render `state` (a scene object) and play it. `label` is shown beside the player. */
export async function preview(state, label) {
  if (busy) return;
  const body = JSON.stringify(state, stripDef);
  const status = $("#mini-status");
  if (!hooked) { studio.addEventListener("play", () => pv.pause()); hooked = true; }   // lazily: audio.js may still be loading when this module runs
  studio.pause();
  pv.pause();
  $("#mini-label").textContent = label;
  status.className = "";
  let url = cache.get(body);
  if (!url) {
    setBusy(true);
    const t0 = performance.now();
    const tick = () => status.textContent = `Rendering… ${((performance.now() - t0) / 1000).toFixed(0)} s (the full composition takes the longest, mostly the first time)`;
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

pv.addEventListener("timeupdate", paint);
pv.addEventListener("loadedmetadata", paint);
pv.addEventListener("play", paint);
pv.addEventListener("pause", paint);
pv.addEventListener("ended", () => { pv.currentTime = 0; paint(); });
$("#mini-play").addEventListener("click", () => pv.paused ? pv.play() : pv.pause());
$("#mini-scrub").addEventListener("input", e => pv.currentTime = +e.target.value);
