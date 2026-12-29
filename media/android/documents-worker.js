// Only local, opaque document handles are accepted by the native resource handler.
importScripts('/tools/pdf.js');
const { PDFDocument, degrees } = PDFLib;
const limit = 64 * 1024 * 1024;
let consumed = 0,
  total = 0;
function range(value, count, max) {
  const picks = [];
  for (const token of (value.trim() || '1-' + count).split(',')) {
    const m = token.trim().match(/^(\d+)(?:\s*-\s*(\d+))?$/);
    if (!m) throw Error('Enter pages like 1, 3-5 or leave blank for all.');
    const start = Number(m[1]),
      end = Number(m[2] || m[1]);
    if (start < 1 || start > count || end < 1 || end > count)
      throw Error('Choose pages between 1 and ' + count + '.');
    const step = start <= end ? 1 : -1;
    for (let p = start; ; p += step) {
      if (++total > max) throw Error('Select up to ' + max + ' pages per export.');
      picks.push(p - 1);
      if (p === end) break;
    }
  }
  return picks;
}
async function read(item) {
  const res = await fetch('/document/' + item.id, { cache: 'no-store' });
  if (!res.ok || !res.body) throw Error('Cannot read file. Select it again.');
  const reader = res.body.getReader();
  const parts = [];
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    consumed += value.length;
    if (consumed > limit) {
      await reader.cancel();
      throw Error('Use up to 64 MB of PDFs at a time.');
    }
    parts.push(value);
  }
  try {
    return await PDFDocument.load(await new Blob(parts).arrayBuffer(), { updateMetadata: false });
  } catch (e) {
    throw Error(
      e instanceof PDFLib.EncryptedPDFError
        ? 'Password-protected PDFs are unsupported.'
        : 'Unable to read this PDF.',
    );
  }
}
async function add(doc, source, picks, rotation) {
  const pages = await doc.copyPages(source, picks);
  for (const page of pages) {
    page.setRotation(degrees((page.getRotation().angle + rotation) % 360));
    doc.addPage(page);
  }
}
async function emit(doc) {
  const bytes = await doc.save();
  // Wait for the native writer between chunks so large selections cannot flood the UI thread.
  for (let i = 0; i < bytes.length; i += 196608) {
    const end = Math.min(i + 196608, bytes.length);
    let binary = '';
    for (let j = i; j < end; j += 16384)
      binary += String.fromCharCode(...bytes.subarray(j, Math.min(j + 16384, end)));
    await new Promise((resolve) => {
      onmessage = resolve;
      postMessage({ chunk: btoa(binary), first: i === 0 });
    });
  }
}
onmessage = async ({ data: { items, split, countOnly } }) => {
  let file = '';
  try {
    const merged = split || countOnly ? null : await PDFDocument.create();
    for (const item of items) {
      file = item.name;
      postMessage({ progress: 'Reading ' + file + '…' });
      const source = await read(item);
      const count = source.getPageCount();
      postMessage({ id: item.id, count });
      if (countOnly) continue;
      const picks = range(item.range, count, split ? 50 : 500);
      if (split) {
        for (const pick of picks) {
          const doc = await PDFDocument.create();
          await add(doc, source, [pick], item.rotation);
          await emit(doc);
        }
      } else await add(merged, source, picks, item.rotation);
    }
    if (merged) await emit(merged);
    postMessage({ done: true });
  } catch (e) {
    postMessage({ error: file + ' · ' + e.message });
  }
};
