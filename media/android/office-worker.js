import { fromPDF } from './office-export.js';
import { readText } from './office-import.js';
importScripts('/tools/pdf.js');

async function read({ id, kind }) {
  const res = await fetch('/office/' + id, { cache: 'no-store' });
  if (!res.ok || !res.body) throw Error('Choose a readable file from device storage.');
  const reader = res.body.getReader(),
    chunks = [];
  const limit = (kind === 'PDF' ? 32 : 16) * 1048576;
  let size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    if ((size += value.length) > limit) {
      await reader.cancel();
      throw Error('File too large. Choose a smaller document.');
    }
    chunks.push(value);
  }
  return new Uint8Array(await new Blob(chunks).arrayBuffer());
}
async function toPDF(lines) {
  const doc = await PDFLib.PDFDocument.create();
  const font = await doc.embedFont(PDFLib.StandardFonts.Helvetica);
  const supported = new Set(font.getCharacterSet());
  const canvas = new OffscreenCanvas(1190, 1684);
  const ctx = canvas.getContext('2d');
  ctx.font = '24px sans-serif';
  const rows = [];
  const widths = new Map();
  let rasterPages = 0;
  async function flush() {
    if (!rows.length) return;
    if (doc.getPageCount() >= 100) throw Error('This document needs more than 100 output pages.');
    const page = doc.addPage([595, 842]);
    if (rows.some((row) => row.image)) {
      // Browser fonts handle scripts beyond the bundled standard PDF font.
      rasterPages++;
      ctx.fillStyle = 'white';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = '#172436';
      rows.forEach(({ s }, i) => ctx.fillText(s, 80, 104 + i * 36, 1030));
      const png = await canvas.convertToBlob();
      page.drawImage(await doc.embedPng(await png.arrayBuffer()), { width: 595, height: 842 });
    } else rows.forEach(({ s }, i) => page.drawText(s, { font, size: 12, x: 40, y: 790 - i * 18 }));
    rows.length = 0;
  }
  for (const { value, section } of lines) {
    if (section) await flush();
    let s = '',
      image = false,
      lineWidth = 0;
    for (const char of value.replace(/[\x00-\x1f]/g, ' ')) {
      const nextImage = image || !supported.has(char.codePointAt(0));
      if (!nextImage && !widths.has(char)) widths.set(char, font.widthOfTextAtSize(char, 12));
      const width = nextImage ? ctx.measureText(s + char).width / 2 : lineWidth + widths.get(char);
      if (width > 510 || s.length >= 200) {
        const split = s.lastIndexOf(' ');
        const end = split > s.length / 2 ? split : s.length;
        rows.push({ s: s.slice(0, end), image });
        if (rows.length === 42) await flush();
        s = s.slice(end).trimStart();
        if (!nextImage) lineWidth = font.widthOfTextAtSize(s + char, 12);
      } else lineWidth = width;
      s += char;
      image = nextImage;
    }
    if (s.trim()) rows.push({ s, image });
    if (rows.length === 42) await flush();
  }
  await flush();
  return [
    await doc.save(),
    doc.getPageCount() +
      ' PDF pages' +
      (rasterPages ? ' · ' + rasterPages + ' image pages for extended characters' : ''),
  ];
}
async function emit(bytes) {
  for (let i = 0; i < bytes.length; i += 196608) {
    let raw = '';
    const end = Math.min(i + 196608, bytes.length);
    for (let j = i; j < end; j += 16384)
      raw += String.fromCharCode(...bytes.subarray(j, Math.min(j + 16384, end)));
    await new Promise((resolve) => {
      self.onmessage = resolve;
      postMessage({ chunk: btoa(raw), first: i === 0 });
    });
  }
}
self.onmessage = async ({ data }) => {
  try {
    const input = await read(data);
    postMessage({ progress: 'Converting on this phone…' });
    const [bytes, summary] =
      data.kind === 'PDF' ? await fromPDF(input, data) : await toPDF(readText(input, data.kind));
    await emit(bytes);
    postMessage({ done: summary });
  } catch (e) {
    postMessage({ error: String(e.message || 'Check the file format and try again.').slice(0, 200) });
  }
};
