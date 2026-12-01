/* scheduler.js: The arrangement under the room map: when each sound plays, and how it moves.

One row per sound. A bar is a clip: the stretch of the scene where that sound is audible.
  Drag a bar to move it, drag either end to trim it.
  Double-click an empty spot in a row, or press Add clip, to add a clip.
  Cut at playhead (or the C key) splits the selected clip in two; Remove clip (or Delete, or a right-click)
  deletes it. Click above the bars to place the playhead: the room map shows the scene at that moment,
  with only the sounds playing then drawn solid.
The strip along the top counts how many sounds play at once; gold means two or more play together.
The thin line under each bar is the sound's movement (a diamond is a position keyframe).

Every sound has an on/off switch at the left of its row. Off keeps the sound, its settings and its clips, but it is
not rendered, and it is greyed out here and on the map.

The model (clips, cuts, overlaps) is in timeline.js. The server turns the same clips into one pq.Score of musical and
spatial events (echo/schedule.py), renders it, and sends it back with /api/scene as ui.schedule: the movement
under the bars and the "Together" readout are drawn from that Score. */

import { $, h, S, ui, colorOf } from "./state.js";
import { markDirty, renderLeft, sourceSwitch } from "./controls.js";
import { requestDraw, fetchScene } from "./scene.js";
import { headTime, seek } from "./audio.js";
import { renderLanes } from "./automation.js";
import { isOn, clipsOf, activeAt, overlaps, ensureClips, addClip, removeClip, cutAt, canCut, clipIndexAt, moveClip, resizeClip } from "./timeline.js";

const GOLD = "#ffcf6b";
const GREY = "#8d97b0";
const ROW = 34, RULER = 22, DENS = 16, HEAD = RULER + DENS;     // layout, in pixels
const PAD_L = 8, PAD_R = 14, BAR_Y = 4, BAR_H = 18, SP_Y = 27, EDGE = 6;
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const fmt = t => (Math.round(t * 10) / 10).toFixed(1);

const cv = $("#sched-canvas");
const cx = cv.getContext("2d");
let selId = null, selI = -1;       // the selected clip: which sound, and which of its clips
let snapStep = 0.5;                // grid for dragging, in seconds (0 = off)
let hoverT = null;                 // time under the pointer, for the hover line
let drag = null;
let lastNow = "", lastTog = "";

const src = () => S.sources[ui.sel];
const L = () => S.length;
const tx = (t, w) => PAD_L + t / Math.max(L(), 0.001) * (w - PAD_L - PAD_R);
const tInv = (x, w) => (x - PAD_L) / (w - PAD_L - PAD_R) * L();
const rowTop = i => HEAD + i * ROW;
const contentH = () => HEAD + Math.max(S.sources.length, 1) * ROW + 6;
const setHelp = t => { $("#sched-help").textContent = t; };
const nowEl = h("span"), togEl = h("span", { class: "tog" });

const DEFAULT_HELP = "Bars are when each sound plays. The thin line under a bar is how it moves (◆ = position keyframe). " +
  "Drag a bar to move it, drag its ends to trim it, double-click an empty spot to add a clip, press C to cut at the playhead, Delete to remove.";

/* ------------------------------------------------------------------ selection */
function selClip() {      // index of the selected clip in the selected sound, or -1
  const s = src();
  if (!s || s.id !== selId) return -1;
  return selI >= 0 && selI < clipsOf(s, L()).length ? selI : -1;
}

function pick(i) { selId = i < 0 || !src() ? null : src().id; selI = i; }

function selectRow(i) {
  if (ui.sel === i) return;
  ui.sel = i;
  renderLeft();           // redraws this editor too
  requestDraw();
}

/* ------------------------------------------------------------------ dock: arrangement or automation */
export function setDock(name) {
  ui.dock = name;
  renderLanes();
  renderSched();
  requestDraw();
}

/* ------------------------------------------------------------------ the tool row and the name column */
function cutTarget() {    // the clip "Cut at playhead" would split, or -1
  const s = src();
  if (!s) return -1;
  const t = headTime(), i = selClip();
  if (i >= 0 && canCut(s, i, t, L())) return i;
  const k = clipIndexAt(s, t, L());
  return k >= 0 && canCut(s, k, t, L()) ? k : -1;
}

function snapSelect() {
  const sel = h("select", { "aria-label": "Snap to grid" },
    [[0, "Off"], [0.1, "0.1 s"], [0.5, "0.5 s"], [1, "1 s"]].map(([v, t]) => h("option", { value: v, text: t })));
  sel.value = String(snapStep);
  sel.addEventListener("change", () => { snapStep = +sel.value; });
  return h("label", { class: "snap", title: "Dragging also snaps to the playhead and to other clips' edges" }, "Snap", sel);
}

function renderTools() {
  const s = src();
  const btn = (text, fn, disabled, title) => h("button", { class: "btn", text, onclick: fn, disabled, title });
  $("#sched-tools").replaceChildren(
    btn("Add clip", addAtHead, !s, "Add a clip for the selected sound at the playhead (or double-click an empty spot in its row)"),
    btn("Cut at playhead", cutAtHead, cutTarget() < 0, "Split the selected clip in two at the playhead (key: C)"),
    btn("Remove clip", removeSelected, selClip() < 0, "Delete the selected clip (key: Delete, or right-click it)"),
    snapSelect());
}

function renderNames() {
  const rows = S.sources.map((s, i) => h("div",
    { class: "sched-name" + (i === ui.sel ? " sel" : "") + (isOn(s) ? "" : " off"), style: `--c:${colorOf(i)};height:${ROW}px` },
    sourceSwitch(s, i),
    h("button", { class: "sched-pick", "aria-pressed": i === ui.sel, title: s.name, onclick: () => selectRow(i) },
      h("i"), h("b", { text: s.name }))));
  $("#sched-names").replaceChildren(
    h("div", { class: "sched-names-head", style: `height:${HEAD}px` }, h("span", { text: "together" })),
    ...rows);
}

export function renderSched() {
  const tabs = [["arrange", "Arrangement"], ["auto", "Automation"]];
  $("#dock-tabs").replaceChildren(...tabs.map(([id, label]) => h("button", {
    class: "dock-tab" + (ui.dock === id ? " cur" : ""), "aria-pressed": ui.dock === id, text: label, onclick: () => setDock(id) })));
  const open = ui.dock === "arrange";
  $("#sched").hidden = !open;
  $("#sched-tools").hidden = !open;
  if (!open) return;
  renderTools();
  renderNames();
  $("#sched-now").replaceChildren(nowEl, togEl);
  lastNow = lastTog = "";
  if (!drag) setHelp(DEFAULT_HELP);
  requestDraw();
}

/* ------------------------------------------------------------------ editing */
function changed() {      // after a whole edit (not every step of a drag)
  markDirty();
  fetchScene();
  renderLeft();           // refreshes the Start Time slider, the tools and the names
  requestDraw();
}

function addAtHead() {
  const s = src();
  if (!s) return;
  const k = addClip(s, headTime(), L());
  if (k < 0) return setHelp("There is no room for a clip there. Move the playhead to a gap in this sound's row.");
  pick(k);
  changed();
  const c = clipsOf(s, L())[k];
  setHelp(`Added a clip to ${s.name}: ${fmt(c.start)}–${fmt(c.end)} s. Drag it, or drag its ends.`);
}

function cutAtHead() {
  const s = src(), i = cutTarget();
  if (!s) return;
  if (i < 0) return setHelp("To cut, place the playhead inside a clip of the selected sound, at least 0.25 s from its ends.");
  cutAt(s, i, headTime(), L());
  pick(i + 1);            // the second half, ready to move or remove
  changed();
  setHelp(`Cut ${s.name} at ${fmt(headTime())} s. The second half is selected: drag it, or press Delete.`);
}

function removeSelected() {
  const s = src(), i = selClip();
  if (!s || i < 0) return;
  removeClip(s, i, L());
  pick(-1);
  changed();
  setHelp(`Removed the clip. ${s.name} ${clipsOf(s, L()).length ? "keeps its other clips." : "no longer plays anywhere. Add a clip to bring it back."}`);
}

/* ------------------------------------------------------------------ snapping */
/* The time a drag lands on: a nearby clip edge, the playhead or the ends of the scene pull it in; otherwise the
   grid. `skip` is the clip being dragged, which must not snap to itself. */
function snapT(t, w, skip) {
  const reach = 7 / Math.max(1, w - PAD_L - PAD_R) * L();       // 7 px, in seconds
  const cands = [0, L(), headTime()];
  S.sources.forEach((s, si) => clipsOf(s, L()).forEach((c, k) => {
    if (!(skip && skip.si === si && skip.k === k)) cands.push(c.start, c.end);
  }));
  let best = null, bd = reach;
  for (const c of cands) { const d = Math.abs(c - t); if (d < bd) { bd = d; best = c; } }
  if (best !== null) return { t: best, hit: true };
  return { t: snapStep > 0 ? Math.round(t / snapStep) * snapStep : t, hit: false };
}

const setHead = (px, w) => seek(clamp(snapT(clamp(tInv(px, w), 0, L()), w).t, 0, L()));

/* ------------------------------------------------------------------ pointer */
const ptr = e => { const b = cv.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };

/* What is under (px, py): { row, k, part }. row -1: not on a row. k -1: an empty spot. part: "l", "r" or "move". */
function hitClip(px, py, w) {
  const row = Math.floor((py - HEAD) / ROW);
  if (py < HEAD || row < 0 || row >= S.sources.length) return { row: -1, k: -1 };
  const top = rowTop(row);
  if (py < top + BAR_Y - 3 || py > top + BAR_Y + BAR_H + 3) return { row, k: -1 };
  const cl = clipsOf(S.sources[row], L());
  for (let k = cl.length - 1; k >= 0; k--) {
    const x0 = tx(cl[k].start, w), x1 = tx(Math.min(cl[k].end, L()), w);
    if (px < x0 - 3 || px > x1 + 3) continue;
    const e = Math.min(EDGE, (x1 - x0) / 3);
    return { row, k, part: px <= x0 + e ? "l" : px >= x1 - e ? "r" : "move" };
  }
  return { row, k: -1 };
}

cv.addEventListener("pointerdown", e => {
  if (e.button === 2) return;
  cv.focus();
  const [px, py] = ptr(e), w = cv.clientWidth;
  if (py < HEAD) {
    drag = { kind: "head" };
    setHead(px, w);
    cv.setPointerCapture(e.pointerId);
    return;
  }
  const hit = hitClip(px, py, w);
  if (hit.row < 0) return;
  selectRow(hit.row);
  if (hit.k >= 0) {
    pick(hit.k);
    renderTools();
    const c = clipsOf(S.sources[hit.row], L())[hit.k];
    drag = { kind: hit.part, row: hit.row, k: hit.k, px0: px, t0: tInv(px, w), start: c.start, end: c.end, moved: false };
  } else {                // an empty spot: put the playhead there (and keep dragging to scrub)
    pick(-1);
    renderTools();
    drag = { kind: "head" };
    setHead(px, w);
  }
  cv.setPointerCapture(e.pointerId);
  requestDraw();
});

cv.addEventListener("pointermove", e => {
  const [px, py] = ptr(e), w = cv.clientWidth;
  hoverT = clamp(tInv(px, w), 0, L());
  if (!drag) {
    const hit = hitClip(px, py, w);
    cv.style.cursor = py < HEAD ? "col-resize" : hit.k >= 0 ? (hit.part === "move" ? "grab" : "ew-resize") : "default";
    if (hit.k >= 0) {
      const s = S.sources[hit.row], c = clipsOf(s, L())[hit.k];
      setHelp(`${s.name}${isOn(s) ? "" : " (off)"}: ${fmt(c.start)}–${fmt(c.end)} s` +
        (c.offset > 0.001 ? `, plays from ${fmt(c.offset)} s into the sound` : "") + ". Drag to move, drag an end to trim.");
    } else setHelp(DEFAULT_HELP);
    requestDraw();
    return;
  }
  if (drag.kind === "head") { setHead(px, w); return; }
  const s = S.sources[drag.row];
  if (!s || (!drag.moved && Math.abs(px - drag.px0) < 3)) return;
  if (!drag.moved) { ensureClips(s, L()); drag.moved = true; cv.style.cursor = drag.kind === "move" ? "grabbing" : "ew-resize"; }
  const skip = { si: drag.row, k: drag.k };
  if (drag.kind === "move") {
    const dur = drag.end - drag.start, ns = drag.start + (tInv(px, w) - drag.t0);
    const a = snapT(ns, w, skip), b = snapT(ns + dur, w, skip);
    let start = a.t;      // start on a clip edge or the playhead, else end on one, else the grid
    if (!a.hit && b.hit) start = b.t - dur;
    else if (a.hit && b.hit && Math.abs(b.t - (ns + dur)) < Math.abs(a.t - ns)) start = b.t - dur;
    moveClip(s, drag.k, start, L());
  } else {
    resizeClip(s, drag.k, drag.kind, snapT(tInv(px, w), w, skip).t, L());
  }
  drag.changed = true;
  const c = s.clips[drag.k];
  setHelp(`${s.name}: ${fmt(c.start)}–${fmt(c.end)} s`);
  markDirty();
  fetchScene();
  requestDraw();
});

const endDrag = () => {
  if (!drag) return;
  const was = drag;
  drag = null;
  if (was.changed) { changed(); setHelp(DEFAULT_HELP); }
  requestDraw();
};
cv.addEventListener("pointerup", endDrag);
cv.addEventListener("pointercancel", endDrag);
cv.addEventListener("pointerleave", () => { hoverT = null; if (!drag) setHelp(DEFAULT_HELP); requestDraw(); });

cv.addEventListener("dblclick", e => {            // an empty spot in a row: a new clip starts there
  const [px, py] = ptr(e), w = cv.clientWidth, hit = hitClip(px, py, w);
  if (hit.row < 0 || hit.k >= 0) return;
  selectRow(hit.row);
  const s = S.sources[hit.row];
  const k = addClip(s, snapT(clamp(tInv(px, w), 0, L()), w).t, L());
  if (k < 0) return setHelp("There is no room for a clip there.");
  pick(k);
  changed();
});

cv.addEventListener("contextmenu", e => {         // right-click a clip to remove it, as with keyframes
  const [px, py] = ptr(e), hit = hitClip(px, py, cv.clientWidth);
  if (hit.row < 0 || hit.k < 0) return;
  e.preventDefault();
  selectRow(hit.row);
  pick(hit.k);
  removeSelected();
});

cv.addEventListener("keydown", e => {
  if (e.metaKey || e.ctrlKey || e.altKey || !src()) return;
  const dir = e.key === "ArrowLeft" ? -1 : e.key === "ArrowRight" ? 1 : 0;
  if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); removeSelected(); }
  else if (e.key === "c" || e.key === "C") { e.preventDefault(); cutAtHead(); }
  else if (dir) {
    e.preventDefault();
    const step = e.shiftKey ? 1 : (snapStep || 0.1), i = selClip(), s = src();
    if (i >= 0) {                                 // nudge the selected clip
      const c = ensureClips(s, L())[i];
      moveClip(s, i, c.start + dir * step, L());
      changed();
    } else seek(clamp(headTime() + dir * step, 0, L()));
  }
});

/* ------------------------------------------------------------------ drawing */
function fit() {
  const dpr = window.devicePixelRatio || 1;
  const r = cv.getBoundingClientRect();
  if (cv.width !== Math.round(r.width * dpr) || cv.height !== Math.round(r.height * dpr)) {
    cv.width = Math.round(r.width * dpr);
    cv.height = Math.round(r.height * dpr);
  }
  return { w: r.width, h: r.height, dpr };
}

function roundRect(x, y, w, hh, r) {
  r = Math.min(r, w / 2, hh / 2);
  cx.beginPath();
  cx.moveTo(x + r, y);
  cx.arcTo(x + w, y, x + w, y + hh, r);
  cx.arcTo(x + w, y + hh, x, y + hh, r);
  cx.arcTo(x, y + hh, x, y, r);
  cx.arcTo(x, y, x + w, y, r);
  cx.closePath();
}

/* "Together" readout: the stretches where two or more sounds play at once, from the server's Score
   (ui.schedule), or from the clips here until the server has answered. */
function togetherText() {
  const name = id => (S.sources.find(s => String(s.id) === String(id)) || {}).name || "?";
  const segs = ui.schedule && ui.schedule.together
    ? ui.schedule.together.map(g => [g.start, g.end, g.tracks.map(name)])
    : overlaps(S.sources, L()).map(g => [g.start, g.end, g.idx.map(i => S.sources[i].name)]);
  if (!segs.length) return "Nothing plays together yet.";
  const shown = segs.slice(0, 4).map(([a, b, n]) => `${fmt(a)}–${fmt(b)} s ${n.join(" + ")}`).join("  ·  ");
  return "Together: " + shown + (segs.length > 4 ? `  ·  and ${segs.length - 4} more` : "");
}

export function drawSched() {
  if (ui.view !== 1 || $("#sched").hidden) return;
  const hpx = contentH() + "px";
  if (cv.style.height !== hpx) cv.style.height = hpx;
  const { w, h: hh, dpr } = fit();
  if (w < 20) return;
  cx.setTransform(dpr, 0, 0, dpr, 0, 0);
  cx.clearRect(0, 0, w, hh);
  const len = L(), t = headTime(), n = S.sources.length;
  const font = spec => spec + " " + getComputedStyle(document.body).fontFamily;

  // row backgrounds
  S.sources.forEach((s, i) => {
    if (i === ui.sel) { cx.fillStyle = "rgba(255,255,255,.04)"; cx.fillRect(0, rowTop(i), w, ROW); }
    else if (i % 2) { cx.fillStyle = "rgba(255,255,255,.015)"; cx.fillRect(0, rowTop(i), w, ROW); }
  });

  // how many sounds play at once: a gold band through the rows wherever two or more do, and a count strip on top
  const segs = overlaps(S.sources, len, 1);
  cx.textAlign = "center";
  cx.textBaseline = "middle";
  cx.font = font("600 10px");
  for (const g of segs) {
    const x0 = tx(g.start, w), x1 = tx(g.end, w), c = g.idx.length;
    if (c >= 2) { cx.fillStyle = "rgba(255,207,107,.07)"; cx.fillRect(x0, HEAD, x1 - x0, n * ROW); }
    cx.fillStyle = c >= 2 ? `rgba(255,207,107,${Math.min(0.4 + 0.15 * (c - 2), 0.9)})` : "rgba(150,165,205,.28)";
    cx.fillRect(x0, RULER + 2, Math.max(x1 - x0 - 1, 1), DENS - 4);
    if (c >= 2 && x1 - x0 > 14) { cx.fillStyle = "#2a2000"; cx.fillText(String(c), (x0 + x1) / 2, RULER + DENS / 2); }
  }

  // time axis
  cx.font = font("11px");
  const step = [1, 2, 5, 10, 15, 30, 60].find(v => len / v <= 10) || 60;
  for (let s = 0; s <= len + 1e-6; s += step) {
    const x = tx(s, w);
    cx.strokeStyle = "rgba(150,165,205,.10)";
    cx.beginPath(); cx.moveTo(x, RULER - 3); cx.lineTo(x, hh); cx.stroke();
    cx.fillStyle = "rgba(150,165,205,.6)";
    cx.textAlign = s === 0 ? "left" : "center";
    cx.fillText(s + " s", x, RULER / 2);
  }

  // the server's spatial events, by sound
  const moves = new Map();
  if (ui.schedule) for (const [time, k] of ui.schedule.events) {
    if (k.type !== "move") continue;
    const key = String(k.track);
    if (!moves.has(key)) moves.set(key, []);
    moves.get(key).push([time, k]);
  }

  const sel = selClip();
  S.sources.forEach((s, i) => {
    const on = isOn(s), col = on ? colorOf(i) : GREY, top = rowTop(i);

    // movement, under the bars
    const mv = moves.get(String(s.id)) || [];
    const path = mv.filter(([, k]) => k.motion === "path");
    cx.globalAlpha = on ? 0.6 : 0.3;
    cx.strokeStyle = col;
    cx.fillStyle = col;
    cx.lineCap = "round";
    const yS = top + SP_Y;
    for (const [time, k] of mv) {
      if (k.motion === "path" || time >= len) continue;
      const x0 = tx(time, w), x1 = tx(Math.min(time + k.duration, len), w);
      cx.lineWidth = k.motion === "Flyby" ? 4 : 2.5;
      cx.beginPath(); cx.moveTo(x0, yS); cx.lineTo(Math.max(x1, x0 + 2), yS); cx.stroke();
      if (k.motion === "Flyby" && x1 - x0 > 8) {          // an arrow: it goes once
        cx.beginPath(); cx.moveTo(x1 + 3, yS); cx.lineTo(x1 - 4, yS - 4); cx.lineTo(x1 - 4, yS + 4); cx.closePath(); cx.fill();
      }
    }
    if (path.length) {
      const xs = path.map(([time]) => tx(time, w));
      cx.lineWidth = 1.5;
      cx.beginPath(); cx.moveTo(xs[0], yS); cx.lineTo(xs[xs.length - 1], yS); cx.stroke();
      for (const x of xs) {
        cx.beginPath(); cx.moveTo(x, yS - 4); cx.lineTo(x + 4, yS); cx.lineTo(x, yS + 4); cx.lineTo(x - 4, yS); cx.closePath(); cx.fill();
      }
    }
    cx.globalAlpha = 1;
    cx.lineCap = "butt";

    // clips
    clipsOf(s, len).forEach((c, k) => {
      if (c.start >= len) return;
      const x0 = tx(c.start, w), x1 = Math.max(tx(Math.min(c.end, len), w), x0 + 2), y = top + BAR_Y;
      const now = on && t >= c.start && t < Math.min(c.end, len);
      cx.globalAlpha = on ? (now ? 1 : 0.72) : 0.3;
      cx.fillStyle = col;
      roundRect(x0, y, x1 - x0, BAR_H, 4);
      cx.fill();
      cx.globalAlpha = 1;
      if (!on) {                                           // switched off: a dashed, empty outline
        cx.setLineDash([4, 3]); cx.strokeStyle = "rgba(141,151,176,.7)"; cx.lineWidth = 1;
        roundRect(x0 + .5, y + .5, x1 - x0 - 1, BAR_H - 1, 4); cx.stroke(); cx.setLineDash([]);
      } else if (now) {
        cx.strokeStyle = "rgba(237,240,247,.9)"; cx.lineWidth = 1.5;
        roundRect(x0, y, x1 - x0, BAR_H, 4); cx.stroke();
      }
      if (i === ui.sel && k === sel) {
        cx.strokeStyle = GOLD; cx.lineWidth = 2.5;
        roundRect(x0 - 1, y - 1, x1 - x0 + 2, BAR_H + 2, 5); cx.stroke();
      }
      if (c.offset > 0.001 && x1 - x0 > 12) {              // a notch: this clip starts partway into its sound
        cx.fillStyle = "rgba(12,16,28,.6)";
        cx.beginPath(); cx.moveTo(x0, y); cx.lineTo(x0 + 7, y); cx.lineTo(x0, y + 7); cx.closePath(); cx.fill();
      }
      if (i === ui.sel && k === sel && x1 - x0 > 70) {
        cx.fillStyle = "#0c101c"; cx.font = font("600 11px"); cx.textAlign = "center"; cx.textBaseline = "middle";
        cx.fillText(`${fmt(c.start)}–${fmt(c.end)} s`, (x0 + x1) / 2, y + BAR_H / 2 + 0.5);
      }
    });
  });

  if (!n) {
    cx.fillStyle = "rgba(190,200,225,.7)"; cx.font = font("13px"); cx.textAlign = "center"; cx.textBaseline = "middle";
    cx.fillText("Add a sound to arrange it.", w / 2, HEAD + ROW / 2);
  }

  // the hover line, then the playhead
  if (hoverT !== null && !drag) {
    const x = tx(hoverT, w);
    cx.setLineDash([3, 3]); cx.strokeStyle = "rgba(237,240,247,.25)"; cx.lineWidth = 1;
    cx.beginPath(); cx.moveTo(x, 0); cx.lineTo(x, hh); cx.stroke(); cx.setLineDash([]);
  }
  const px = tx(clamp(t, 0, len), w);
  cx.strokeStyle = "rgba(237,240,247,.9)"; cx.lineWidth = 1.5;
  cx.beginPath(); cx.moveTo(px, 0); cx.lineTo(px, hh); cx.stroke();
  cx.fillStyle = "#edf0f7";
  cx.beginPath(); cx.moveTo(px - 5, 0); cx.lineTo(px + 5, 0); cx.lineTo(px, 7); cx.closePath(); cx.fill();

  // readout: who is playing at the playhead, and the overlaps over the whole scene
  const names = S.sources.filter(s => activeAt(s, t, len)).map(s => s.name);
  const now = `At ${fmt(t)} s: ${names.length ? names.join(" + ") : "nothing is playing"}.`;
  if (now !== lastNow) { nowEl.textContent = now; lastNow = now; }
  const tog = togetherText();
  if (tog !== lastTog) { togEl.textContent = tog; togEl.title = tog; lastTog = tog; }
}
