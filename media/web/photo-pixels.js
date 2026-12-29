// Shared by the small interactive preview and the full-size export worker.
export function dimensions(image, settings, maxEdge) {
  const { turn, crop } = settings;
  const width = turn % 180 ? image.height : image.width;
  const height = turn % 180 ? image.width : image.height;
  const w = Math.max(1, Math.round(width * crop.w)),
    h = Math.max(1, Math.round(height * crop.h));
  const scale = Math.min(1, maxEdge / Math.max(w, h), Math.sqrt(12000000 / (w * h)));
  return { w: Math.max(1, Math.round(w * scale)), h: Math.max(1, Math.round(h * scale)), width, height };
}

function clearBackground(data, w, h, point, threshold) {
  const x = Math.min(w - 1, Math.floor(point.x * w)),
    y = Math.min(h - 1, Math.floor(point.y * h));
  const seed = (y * w + x) * 4;
  const r = data[seed],
    g = data[seed + 1],
    b = data[seed + 2];
  const pending = new Uint32Array(w * h);
  let end = 0;
  // Only clear pixels connected to an edge or the sampled region. A cleared
  // pixel also marks a visited position so the queue never exceeds w*h.
  function visit(i) {
    const p = i * 4;
    if (
      !data[p + 3] ||
      Math.abs(data[p] - r) > threshold ||
      Math.abs(data[p + 1] - g) > threshold ||
      Math.abs(data[p + 2] - b) > threshold
    )
      return;
    data[p] = data[p + 1] = data[p + 2] = data[p + 3] = 0;
    pending[end++] = i;
  }
  visit(y * w + x);
  for (let i = 0; i < w; i++) {
    visit(i);
    visit((h - 1) * w + i);
  }
  for (let j = 0; j < h; j++) {
    visit(j * w);
    visit(j * w + w - 1);
  }
  for (let k = 0; k < end; k++) {
    const i = pending[k];
    if (i >= w) visit(i - w);
    if (i < w * (h - 1)) visit(i + w);
    if (i % w) visit(i - 1);
    if (i % w !== w - 1) visit(i + 1);
  }
}

export function paint(canvas, image, settings, maxEdge) {
  const { turn, crop, mirror, brightness, contrast, saturation, cutout, point, tolerance, type } =
    settings;
  const { w, h, width, height } = dimensions(image, settings, maxEdge);
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  ctx.save();
  if (type === 'image/jpeg') {
    ctx.fillStyle = 'white';
    ctx.fillRect(0, 0, w, h);
  }
  ctx.scale(w / (width * crop.w), h / (height * crop.h));
  ctx.translate(width * (0.5 - crop.x), height * (0.5 - crop.y));
  if (mirror) ctx.scale(-1, 1);
  ctx.rotate((turn * Math.PI) / 180);
  ctx.drawImage(image, -image.width / 2, -image.height / 2);
  ctx.restore();
  if (!cutout && !brightness && !contrast && saturation === 100) return;
  const frame = ctx.getImageData(0, 0, w, h),
    data = frame.data;
  if (cutout) clearBackground(data, w, h, point, tolerance);
  else {
    const gain = 1 + contrast / 100,
      offset = brightness * 2.55 + 128 * (1 - gain),
      color = saturation / 100;
    for (let i = 0; i < data.length; i += 4) {
      const gray = (data[i] * 0.2126 + data[i + 1] * 0.7152 + data[i + 2] * 0.0722) * (1 - color);
      for (let j = i; j < i + 3; j++) data[j] = (gray + data[j] * color) * gain + offset;
    }
  }
  ctx.putImageData(frame, 0, 0);
}
