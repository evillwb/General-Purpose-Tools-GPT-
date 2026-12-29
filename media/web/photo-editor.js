import { paint, dimensions } from './photo-pixels.js';

export function photoEditor({ el, block, text, btn, field, type }) {
  const input = el('input', { type: 'file', accept: 'image/jpeg,image/png,image/webp' });
  const canvas = el('canvas', { className: 'photo-live', hidden: true });
  const info = text('small', '');
  const hint = text('small', '');
  const controls = block('stack cut');
  const root = block('stack', field('Choose a still image', input), hint, canvas, info, controls);
  const full = () => ({ x: 0, y: 0, w: 1, h: 1 });
  let image,
    source,
    cutout = false,
    crop = full(),
    turn = 0,
    mirror = false,
    point = { x: 0.01, y: 0.01 },
    drag,
    selection;
  const sliders = {};
  function slider(key, label, min, max, value) {
    const node = el('input', { type: 'range', min, max, value });
    node.setAttribute('aria-label', label);
    const caption = text('span', '');
    const update = () => (caption.textContent = label + ' · ' + node.value);
    node.oninput = () => {
      update();
      render();
    };
    update();
    sliders[key] = {
      node,
      field: el('label', {}, caption, node),
      reset() {
        node.value = value;
        update();
      },
    };
  }
  slider('brightness', 'Brightness', -60, 60, 0);
  slider('contrast', 'Contrast', -80, 100, 0);
  slider('saturation', 'Saturation', 0, 200, 100);
  slider('tolerance', 'Color tolerance', 0, 160, 30);
  const apply = btn('Apply crop', () => {
    if (!selection) return;
    crop = {
      x: crop.x + selection.x * crop.w,
      y: crop.y + selection.y * crop.h,
      w: crop.w * selection.w,
      h: crop.h * selection.h,
    };
    render();
  });
  const undo = btn('Full frame', () => {
    crop = full();
    render();
  });
  const flip = btn('Mirror', () => {
    mirror = !mirror;
    crop.x = Math.max(0, 1 - crop.x - crop.w);
    render();
  });
  const rotate = btn('Rotate 90°', () => {
    turn = (turn + (mirror ? 270 : 90)) % 360;
    crop = { x: Math.max(0, 1 - crop.y - crop.h), y: crop.x, w: crop.h, h: crop.w };
    render();
  });
  const reset = btn('Reset edits', defaults);
  function defaults() {
    turn = 0;
    mirror = false;
    point = { x: 0.01, y: 0.01 };
    crop = full();
    for (const s of Object.values(sliders)) s.reset();
    render();
  }
  function settings() {
    return {
      turn,
      mirror,
      crop,
      cutout,
      point,
      type: cutout ? 'image/png' : type.value,
      ...Object.fromEntries(Object.entries(sliders).map(([key, { node }]) => [key, +node.value])),
    };
  }
  function render() {
    selection = drag = null;
    apply.disabled = true;
    undo.disabled = crop.w === 1 && crop.h === 1;
    flip.setAttribute('aria-pressed', String(mirror));
    canvas.hidden = controls.hidden = !image;
    if (!image) return;
    const config = settings();
    const { w, h } = dimensions(source, config, Infinity);
    info.textContent = 'Output · ' + w + ' × ' + h + ' px' + (cutout ? ' · Transparent PNG' : '');
    paint(canvas, image, config, 700);
  }
  function position(e) {
    const r = canvas.getBoundingClientRect();
    const unit = (v) => Math.min(1, Math.max(0, v));
    return { x: unit((e.clientX - r.x) / r.width), y: unit((e.clientY - r.y) / r.height) };
  }
  canvas.onpointerdown = (e) => {
    if (!image || drag) return;
    if (cutout) {
      point = position(e);
      render();
      return;
    }
    render();
    drag = { start: position(e), id: e.pointerId };
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove = (e) => {
    if (!drag || drag.id !== e.pointerId) return;
    const a = drag.start,
      b = position(e);
    selection = {
      x: Math.min(a.x, b.x),
      y: Math.min(a.y, b.y),
      w: Math.abs(a.x - b.x),
      h: Math.abs(a.y - b.y),
    };
    paint(canvas, image, settings(), 700);
    const ctx = canvas.getContext('2d');
    const x = selection.x * canvas.width,
      y = selection.y * canvas.height,
      w = selection.w * canvas.width,
      h = selection.h * canvas.height;
    ctx.fillStyle = '#10121a88';
    ctx.beginPath();
    ctx.rect(0, 0, canvas.width, canvas.height);
    ctx.rect(x, y, w, h);
    ctx.fill('evenodd');
    ctx.strokeStyle = '#79ebd1';
    ctx.lineWidth = 3;
    ctx.strokeRect(x, y, w, h);
    apply.disabled = w < 6 || h < 6;
    undo.disabled = false;
  };
  canvas.onlostpointercapture = (e) => {
    if (drag?.id !== e.pointerId) return;
    drag = null;
    if (apply.disabled) render();
  };
  type.onchange = () => {
    if (root.isConnected) render();
  };
  function release() {
    image?.close();
    image = source = null;
    info.textContent = '';
    canvas.width = canvas.height = 1;
    defaults();
  }
  input.onchange = async () => {
    release();
    const file = input.files[0];
    if (!file) return;
    info.textContent = 'Opening image…';
    try {
      if (file.size > 64 * 1048576) throw Error();
      const original = await createImageBitmap(file);
      try {
        if (input.files[0] !== file) return;
        const { width, height } = original;
        if (width * height > 48000000) throw Error();
        const ratio = Math.min(1, 1200 / Math.max(width, height));
        const preview = await createImageBitmap(original, {
          resizeWidth: Math.max(1, Math.round(width * ratio)),
          resizeHeight: Math.max(1, Math.round(height * ratio)),
        });
        if (input.files[0] !== file) {
          preview.close();
          return;
        }
        image = preview;
        source = { width, height };
        render();
      } finally {
        original.close();
      }
    } catch {
      if (input.files[0] === file) {
        release();
        info.textContent = 'Choose a JPG, PNG or WebP up to 48 megapixels and 64 MiB.';
      }
    }
  };
  return {
    show(remove) {
      if (remove !== cutout) {
        cutout = remove;
        defaults();
      }
      hint.textContent = remove
        ? 'Tap a background color to clear similar pixels along the edges and around your tap. Best with a plain background.'
        : 'Drag a rectangle, then tap Apply crop. Use the sliders to adjust color. Output is limited to 12 megapixels.';
      controls.replaceChildren(
        ...(remove
          ? [sliders.tolerance.field]
          : [
              block('row', apply, undo),
              block('row', rotate, flip),
              sliders.brightness.field,
              sliders.contrast.field,
              sliders.saturation.field,
              field('Format', type),
            ]),
        reset,
      );
      render();
      return root;
    },
    file: () => image && input.files[0],
    pending: () => !!selection,
    settings,
    clear() {
      input.value = '';
      release();
    },
  };
}
