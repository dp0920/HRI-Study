// Draws the maze walls and the tracked Sphero over the video.

const TRACK_COLOR = "#00b4ff";
const WARN_COLOR = "#ff3030";

// Where the frame sits inside the box when scaled to fit.
export function containRect(box, frame) {
  const scale = Math.min(box.width / frame.width, box.height / frame.height);
  return { scale, ox: (box.width - frame.width * scale) / 2, oy: (box.height - frame.height * scale) / 2 };
}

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

  // A ring on the Sphero, red when a hit is predicted.
  if (track && track.sphero) {
    const trial = Boolean(track.study && track.study.running);
    const [x, y, rad] = track.sphero.px;
    ctx.strokeStyle = track.warn && !trial ? WARN_COLOR : TRACK_COLOR;
    ctx.lineWidth = 3 * px;
    ctx.beginPath();
    ctx.arc(x, y, rad + 4 * px, 0, 2 * Math.PI);
    ctx.stroke();
  }
}
