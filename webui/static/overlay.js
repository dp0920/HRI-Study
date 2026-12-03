// Drawing: the maze in perspective over the video, the corner clicks, and the small top-down map.
import { containRect } from "./coords.js";

// Grid walls as [x1, y1, x2, y2] in cell units (row 0 = far side), for the top-down map.
export function gridSegments(maze) {
  const segs = [];
  maze.walls.h.forEach((row, r) => row.forEach((wall, c) => {
    if (wall) segs.push([c, r, c + 1, r]);
  }));
  maze.walls.v.forEach((row, r) => row.forEach((wall, c) => {
    if (wall) segs.push([c, r, c, r + 1]);
  }));
  return segs;
}

const CLICK_COLOR = "#ff40a0";
const TRACK_COLOR = "#00b4ff";
const WARN_COLOR = "#ff3030";

// track: the latest "track" message (the Sphero as the camera sees it), or null.
export function drawOverlay(canvas, state, track = null) {
  const dpr = window.devicePixelRatio || 1;
  const box = { width: canvas.clientWidth, height: canvas.clientHeight };
  canvas.width = box.width * dpr;
  canvas.height = box.height * dpr;
  const ctx = canvas.getContext("2d");
  const r = containRect(box, state.frame);
  ctx.setTransform(dpr * r.scale, 0, 0, dpr * r.scale, dpr * r.ox, dpr * r.oy); // draw in frame pixels
  const px = 1 / r.scale; // one screen pixel, in frame pixels

  if (state.maze) {
    ctx.strokeStyle = "#0f0";
    ctx.lineCap = "round";
    for (const [x1, y1, x2, y2, t] of state.maze.segments) {
      ctx.lineWidth = Math.max(t, 2 * px);
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
    }
  }

  // corner clicks so far: numbered dots joined in order
  const clicks = state.clicks || [];
  if (clicks.length) {
    ctx.strokeStyle = ctx.fillStyle = CLICK_COLOR;
    ctx.lineWidth = 2 * px;
    ctx.beginPath();
    clicks.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    ctx.stroke();
    ctx.font = `bold ${16 * px}px sans-serif`;
    clicks.forEach(([x, y], i) => {
      ctx.beginPath();
      ctx.arc(x, y, 6 * px, 0, 2 * Math.PI);
      ctx.fill();
      ctx.fillText(String(i + 1), x + 10 * px, y - 10 * px);
    });
  }

  // the tracked Sphero: a ring, so you can see tracking works. Blue; red while a wall hit is predicted,
  // except during a trial: a red ring would be a visual warning in every condition.
  if (track && track.sphero) {
    const trial = Boolean(track.study && track.study.running);
    const [x, y, r] = track.sphero.px;
    ctx.strokeStyle = track.warn && !trial ? WARN_COLOR : TRACK_COLOR;
    ctx.lineWidth = 3 * px;
    ctx.beginPath();
    ctx.arc(x, y, r + 4 * px, 0, 2 * Math.PI);
    ctx.stroke();
  }
}

// The small map: the same walls seen from above, scaled to fit the canvas.
export function drawMinimap(canvas, state) {
  const ctx = canvas.getContext("2d");
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const m = state.maze;
  if (!m) return;
  const s = Math.min((canvas.width - 16) / m.cols, (canvas.height - 16) / m.rows);
  ctx.setTransform(s, 0, 0, s, (canvas.width - m.cols * s) / 2, (canvas.height - m.rows * s) / 2);
  ctx.strokeStyle = "#222";
  ctx.lineWidth = 2 / s;
  ctx.lineCap = "square";
  ctx.beginPath();
  for (const [x1, y1, x2, y2] of gridSegments(m)) {
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
  }
  ctx.stroke();
}
