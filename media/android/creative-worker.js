import { paint } from '../web/photo-pixels.js';
importScripts('/tools/qr.js', '/tools/pdf.js');
function qr(value) {
  qrcode.stringToBytes = qrcode.stringToBytesFuncs['UTF-8'];
  const code = qrcode(0, 'M');
  code.addData(value);
  code.make();
  const n = code.getModuleCount(),
    size = (n + 8) * 8;
  const canvas = new OffscreenCanvas(size, size),
    ctx = canvas.getContext('2d');
  ctx.fillStyle = 'white';
  ctx.fillRect(0, 0, size, size);
  ctx.fillStyle = 'black';
  for (let y = 0; y < n; y++)
    for (let x = 0; x < n; x++) if (code.isDark(y, x)) ctx.fillRect((x + 4) * 8, (y + 4) * 8, 8, 8);
  return canvas.convertToBlob();
}
async function encode(bitmap, { width, height, mode, type, budget, turn, adjustments }) {
  if (adjustments) {
    if (bitmap.width * bitmap.height > 48000000) throw Error('Use a smaller image.');
    const canvas = new OffscreenCanvas(1, 1);
    paint(canvas, bitmap, adjustments, Infinity);
    return canvas.convertToBlob({ type, quality: 0.94 });
  }
  const bound =
    mode === 'resize' ? [width, height] : mode === 'scan' ? [2400, 2400] : [Infinity, Infinity];
  const rotated = turn % 180 !== 0;
  const w = rotated ? bitmap.height : bitmap.width,
    h = rotated ? bitmap.width : bitmap.height;
  let scale = Math.min(1, bound[0] / w, bound[1] / h);
  if (!w || !h || w * h > 48000000) throw Error('Use a still image up to 48 megapixels.');
  const canvas = new OffscreenCanvas(1, 1);
  while (true) {
    canvas.width = Math.max(1, Math.round(w * scale));
    canvas.height = Math.max(1, Math.round(h * scale));
    const ctx = canvas.getContext('2d');
    if (type === 'image/jpeg') {
      ctx.fillStyle = 'white';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
    }
    ctx.translate(canvas.width / 2, canvas.height / 2);
    ctx.rotate((turn * Math.PI) / 180);
    const a = rotated ? canvas.height : canvas.width,
      b = rotated ? canvas.width : canvas.height;
    ctx.drawImage(bitmap, -a / 2, -b / 2, a, b);
    if (mode !== 'compress') return canvas.convertToBlob({ type, quality: 0.93 });
    let lo = 35,
      hi = 95,
      best;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      const blob = await canvas.convertToBlob({ type, quality: mid / 100 });
      if (blob.size <= budget) {
        best = blob;
        lo = mid + 1;
      } else hi = mid - 1;
    }
    if (best) return best;
    if (Math.max(canvas.width, canvas.height) <= 32) throw Error('Choose a larger target size.');
    scale *= 0.75;
  }
}
async function emit(blob) {
  for (let offset = 0; offset < blob.size; offset += 196608) {
    const bytes = new Uint8Array(await blob.slice(offset, offset + 196608).arrayBuffer());
    let raw = '';
    for (let j = 0; j < bytes.length; j += 16384)
      raw += String.fromCharCode(...bytes.subarray(j, j + 16384));
    await new Promise((resolve) => {
      onmessage = resolve;
      postMessage({ chunk: btoa(raw), first: !offset });
    });
  }
}
onmessage = async ({ data }) => {
  try {
    const { mode, files, type, value } = data;
    if (mode === 'qr') {
      const code = await qr(value);
      postMessage({ preview: code });
      await emit(code);
    } else {
      const pdf = mode === 'scan' ? await PDFLib.PDFDocument.create() : null;
      for (const [n, file] of files.entries()) {
        postMessage({ progress: 'Processing ' + (n + 1) + ' of ' + files.length });
        const image = await createImageBitmap(file);
        let result;
        try {
          result = await encode(image, data);
        } finally {
          image.close();
        }
        if (result.type !== type) throw Error('This phone cannot encode the selected format.');
        if (!n) postMessage({ preview: result });
        if (pdf) {
          const pic = await pdf.embedJpg(await result.arrayBuffer());
          const page = pdf.addPage([pic.width / 2, pic.height / 2]);
          page.drawImage(pic, { width: page.getWidth(), height: page.getHeight() });
        } else await emit(result);
      }
      if (pdf) await emit(new Blob([await pdf.save()]));
    }
    postMessage({ done: true });
  } catch (e) {
    postMessage({ error: e.message || 'Try a smaller image or shorter QR text.' });
  }
};
