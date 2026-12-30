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
async function read(item, repair = false) {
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
    let bytes = new Uint8Array(await new Blob(parts).arrayBuffer());
    if (repair) {
      const head = new TextDecoder('latin1').decode(bytes.subarray(0, 1024));
      if (!head.includes('%PDF-') && /^\s*\d+\s+\d+\s+obj\b/.test(head)) {
        bytes = new Uint8Array(await new Blob(['%PDF-1.7\n', bytes]).arrayBuffer());
      }
    }
    return await PDFDocument.load(bytes, { updateMetadata: false });
  } catch (e) {
    throw Error(
      e instanceof PDFLib.EncryptedPDFError
        ? 'Password-protected PDFs are unsupported.'
        : 'Unable to read this PDF.',
    );
  }
}
let serial = 0;
async function add(doc, source, picks, rotation, settings) {
  const pages = await doc.copyPages(source, picks);
  for (const page of pages) {
    page.setRotation(degrees((page.getRotation().angle + rotation) % 360));
    const { x, y, width: w, height: h } = page.getCropBox();
    const inset = settings.margin / 100;
    if (inset) page.setCropBox(x + w * inset, y + h * inset, w * (1 - 2 * inset), h * (1 - 2 * inset));
    if (settings.mark || settings.numbers) {
      const font = await doc.embedFont(PDFLib.StandardFonts.Helvetica);
      const rotation = (page.getRotation().angle + 360) % 360;
      const W = rotation % 180 ? h : w,
        H = rotation % 180 ? w : h;
      const stamp = (label, opacity, size, lower) => {
        const unit = font.widthOfTextAtSize(label, 1);
        size = Math.min(size, (W * (0.95 - 2 * inset)) / unit);
        const a = (W - unit * size) / 2,
          b = lower ? inset * H + Math.min(14, H * 0.04) : H / 2 - size / 3;
        const [dx, dy] = { 0: [a, b], 90: [w - b, a], 180: [w - a, h - b], 270: [b, h - a] }[rotation];
        page.drawText(label, { font, size, x: x + dx, y: y + dy, opacity, rotate: degrees(rotation) });
      };
      if (settings.mark) stamp(settings.mark, 0.24, 48, false);
      if (settings.numbers) stamp(String(++serial), 1, 11, true);
    }
    doc.addPage(page);
  }
}
async function raster(doc, item, pick, compact) {
  const res = await fetch('/raster/' + item.id + '/' + pick + '/' + (compact ? 'compact' : 'full'), {
    cache: 'no-store',
  });
  if (!res.ok) throw Error('Page rendering failed. Choose a local, readable PDF.');
  const bytes = new Uint8Array(await res.arrayBuffer());
  if (!compact) return emit(bytes);
  const image = await doc.embedJpg(bytes);
  const page = doc.addPage([image.width / 2, image.height / 2]);
  page.drawImage(image, { width: page.getWidth(), height: page.getHeight() });
}
// Render each pair at a bounded resolution. Keep the second page visible for context.
async function compare(items) {
  if (items.length !== 2) throw Error('Select two PDFs.');
  const [before, after] = items;
  const ranges = [];
  for (const item of items) {
    total = 0;
    const doc = await read(item);
    ranges.push(range(item.range, doc.getPageCount(), 20));
  }
  if (ranges[0].length !== ranges[1].length)
    throw Error('Choose equal page counts using the Pages fields.');
  const output = await PDFDocument.create();
  const canvas = new OffscreenCanvas(1, 1);
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  async function pixels(item, index, first) {
    const res = await fetch('/raster/' + item.id + '/' + index + '/compare', { cache: 'no-store' });
    if (!res.ok) throw Error('Could not render that page. Choose a local PDF.');
    const page = await createImageBitmap(await res.blob());
    try {
      if (first) {
        canvas.width = page.width;
        canvas.height = page.height;
      } else if (Math.abs((page.width * canvas.height) / (canvas.width * page.height) - 1) > 0.01) {
        throw Error('Compared pages must have the same proportions.');
      }
      ctx.drawImage(page, 0, 0, canvas.width, canvas.height);
      return ctx.getImageData(0, 0, canvas.width, canvas.height);
    } finally {
      page.close();
    }
  }
  for (let i = 0; i < ranges[0].length; i++) {
    postMessage({ progress: 'Comparing pair ' + (i + 1) + ' of ' + ranges[0].length });
    const a = ranges[0][i],
      b = ranges[1][i];
    const left = (await pixels(before, a, true)).data;
    const right = await pixels(after, b, false);
    const data = right.data;
    let changed = false;
    for (let j = 0; j < data.length; j += 4) {
      if (
        Math.max(
          Math.abs(data[j] - left[j]),
          Math.abs(data[j + 1] - left[j + 1]),
          Math.abs(data[j + 2] - left[j + 2]),
        ) > 45
      ) {
        data[j] = 226;
        data[j + 1] = 18;
        data[j + 2] = 32;
        changed = true;
      } else {
        const gray = 100 + (data[j] + data[j + 1] + data[j + 2]) / 5;
        data[j] = data[j + 1] = data[j + 2] = gray;
      }
    }
    ctx.putImageData(right, 0, 0);
    const blob = await canvas.convertToBlob({ type: 'image/jpeg', quality: 0.9 });
    const image = await output.embedJpg(await blob.arrayBuffer());
    const width = 520,
      height = (width * image.height) / image.width;
    const page = output.addPage([width, height + 28]);
    page.drawImage(image, { width, height });
    page.drawText(
      'First p.' +
        (a + 1) +
        ' / Second p.' +
        (b + 1) +
        '   -   ' +
        (changed ? 'Visual changes marked in red' : 'No visible changes detected'),
      { x: 10, y: height + 9, size: 11 },
    );
  }
  await emit(output);
}
async function emit(doc) {
  const bytes = doc instanceof Uint8Array ? doc : await doc.save();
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
function getFields(doc) {
  return doc
    .getForm()
    .getFields()
    .filter((f) => !f.isReadOnly())
    .flatMap((f) => {
      const name = f.getName();
      if (f instanceof PDFLib.PDFTextField && !f.isPassword())
        return [{ name, kind: 'text', value: f.getText() || '' }];
      if (f instanceof PDFLib.PDFCheckBox) return [{ name, kind: 'check', value: f.isChecked() }];
      if (f instanceof PDFLib.PDFDropdown)
        return [{ name, kind: 'choice', value: f.getSelected()[0] || '', options: f.getOptions() }];
      if (f instanceof PDFLib.PDFRadioGroup)
        return [{ name, kind: 'choice', value: f.getSelected() || '', options: f.getOptions() }];
      return [];
    });
}
async function edit(doc, data) {
  if (doc.getPageCount() > 500) throw Error('Use a document with up to 500 pages.');
  if (data.ink) {
    const page = doc.getPage(data.index);
    const { x, y, width: w, height: h } = page.getCropBox();
    const angle = ((page.getRotation().angle % 360) + 360) % 360;
    const [dx, dy] = { 0: [0, 0], 90: [w, 0], 180: [w, h], 270: [0, h] }[angle];
    page.drawImage(await doc.embedPng(data.ink), {
      x: x + dx,
      y: y + dy,
      width: angle % 180 ? h : w,
      height: angle % 180 ? w : h,
      rotate: degrees(angle),
    });
  } else {
    const form = doc.getForm();
    for (const { name, kind, value } of data.fields) {
      const f = form.getField(name);
      if (f.isReadOnly()) continue;
      if (kind === 'text') f.setText(value);
      else if (kind === 'check') value ? f.check() : f.uncheck();
      else if (value) f.select(value);
      else f.clear();
    }
    if (data.flatten) form.flatten();
  }
  await emit(doc);
}
// Rebuild from the reachable page tree only. Scanning arbitrary page objects
// can restore deleted content from older revisions of the same document.
async function repair(item) {
  postMessage({ progress: 'Scanning PDF objects…' });
  const source = await read(item, true);
  const count = source.getPageCount();
  if (!count || count > 500) throw Error('Repair needs 1 to 500 readable pages.');
  postMessage({ id: item.id, count });
  const output = await PDFDocument.create();
  const pages = await output.copyPages(source, source.getPageIndices());
  for (const page of pages) {
    const { width, height } = page.getSize();
    if (!(width > 0 && height > 0 && Number.isFinite(width + height)))
      throw Error('Invalid page dimensions.');
    output.addPage(page);
  }
  postMessage({ progress: 'Checking rebuilt PDF…' });
  const bytes = await output.save({ useObjectStreams: false, addDefaultPage: false });
  if (bytes.length > 2 * limit) throw Error('Repaired PDF exceeds 128 MB.');
  const check = await PDFDocument.load(bytes, { throwOnInvalidObject: true, updateMetadata: false });
  if (check.getPageCount() !== count) throw Error('Could not verify all pages.');
  await emit(bytes);
}
onmessage = async ({ data: { items, split, countOnly, settings, inspect } }) => {
  let file = '';
  try {
    if (inspect) {
      file = inspect.name;
      postMessage({ fields: getFields(await read(inspect)) });
      return;
    }
    if (!countOnly && settings.repair) {
      if (items.length !== 1) throw Error('Choose exactly one PDF to repair.');
      file = items[0].name;
      await repair(items[0]);
      postMessage({ done: true });
      return;
    }
    if (!countOnly && settings.compare) {
      await compare(items);
      postMessage({ done: true });
      return;
    }
    if (settings.edit) {
      file = items[0].name;
      await edit(await read(items[0]), settings.edit);
      postMessage({ done: true });
      return;
    }
    const merged = split || countOnly ? null : await PDFDocument.create();
    for (const item of items) {
      file = item.name;
      postMessage({ progress: 'Reading ' + file + '…' });
      const source = await read(item);
      const count = source.getPageCount();
      postMessage({ id: item.id, count });
      if (countOnly) continue;
      const picks = range(item.range, count, split ? 50 : 500);
      if (settings.raster) {
        for (const pick of picks) {
          postMessage({ progress: 'Rendering page ' + (pick + 1) + ' of ' + count });
          await raster(merged, item, pick, !split);
        }
      } else if (split) {
        for (const pick of picks) {
          const doc = await PDFDocument.create();
          await add(doc, source, [pick], item.rotation, settings);
          await emit(doc);
        }
      } else await add(merged, source, picks, item.rotation, settings);
    }
    if (merged) await emit(merged);
    postMessage({ done: true });
  } catch (e) {
    postMessage({ error: file + ' · ' + e.message });
  }
};
