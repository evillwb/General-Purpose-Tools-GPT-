import { pages, readFile } from './local-files.js';
importScripts('/tools/pdf.js', '/ocr-core.js');

async function recognizer(layout, language) {
  if (!['eng', 'msa+eng', 'chi_sim+eng'].includes(language))
    throw Error('Choose an installed language.');
  const core = await TesseractCore({ wasmBinary: await readFile('/ocr-core.wasm', 5 * 1048576) });
  for (const code of language.split('+')) {
    const file = '/' + code + '.traineddata';
    core.FS.writeFile(file, await readFile(file, 8 * 1048576));
  }
  const api = new core.TessBaseAPI();
  if (api.Init('/', language, 1) !== 0) throw Error('Could not start offline recognition.');
  api.SetPageSegMode(layout === 'block' ? 6 : 3);
  return async (canvas) => {
    const png = await canvas.convertToBlob();
    core.FS.writeFile('/input', new Uint8Array(await png.arrayBuffer()));
    if (api.SetImageFile(1, 0) !== 0) throw Error('Could not open the scanned page.');
    core.FS.unlink('/input');
    api.SetSourceResolution(240);
    if (api.Recognize(null) < 0) throw Error('Could not read the page.');
    const text = api.GetUTF8Text().trim();
    const words = api
      .GetTSVText(0)
      .split('\n')
      .map((row) => row.split('\t'))
      .filter((c) => c[0] === '5' && c[11]);
    api.Clear();
    return { text, words };
  };
}

// Put invisible selectable words over a fresh image. Only rendered pixels are carried over.
function layer(page, font, words, sx, sy) {
  const p = PDFLib,
    supported = new Set(font.getCharacterSet());
  const ops = [
    p.pushGraphicsState(),
    p.beginText(),
    p.setTextRenderingMode(p.TextRenderingMode.Invisible),
  ];
  const key = page.node.newFontDictionary(font.name, font.ref);
  for (const cells of words) {
    const [x, y, w, h] = cells.slice(6, 10).map(Number);
    const word = Array.from(cells[11])
      .filter((c) => supported.has(c.codePointAt(0)))
      .join('');
    if (!word || !w || !h) continue;
    const size = h * sy * 1.12;
    const width = font.widthOfTextAtSize(word, size);
    if (!width) continue;
    ops.push(
      p.setFontAndSize(key, size),
      p.setTextMatrix((w * sx) / width, 0, 0, 1, x * sx, page.getHeight() - (y + h * 0.94) * sy),
      p.showText(font.encodeText(word)),
    );
  }
  ops.push(p.endText(), p.popGraphicsState());
  for (let i = 0; i < ops.length; i += 2048) page.pushOperators(...ops.slice(i, i + 2048));
}
async function render(blob, turn) {
  const image = await createImageBitmap(blob);
  try {
    if (image.width * image.height > 48000000) throw Error('Choose an image up to 48 megapixels.');
    const scale = Math.min(1, 2400 / Math.max(image.width, image.height));
    const w = Math.max(1, Math.round(image.width * scale)),
      h = Math.max(1, Math.round(image.height * scale));
    const canvas = turn % 180 ? new OffscreenCanvas(h, w) : new OffscreenCanvas(w, h);
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.translate(canvas.width / 2, canvas.height / 2);
    ctx.rotate((turn * Math.PI) / 180);
    ctx.drawImage(image, -w / 2, -h / 2, w, h);
    return canvas;
  } finally {
    image.close();
  }
}
self.onmessage = async ({ data: { item, range, layout, language = 'eng', turn, receipt } }) => {
  try {
    const bytes = await readFile('/scan/' + item.id, 32 * 1048576);
    const source = item.pdf ? await PDFLib.PDFDocument.load(bytes, { updateMetadata: false }) : null;
    const picks = source ? pages(range, source.getPageCount(), receipt ? 1 : 10) : [1];
    postMessage({ progress: 'Starting offline OCR…' });
    const recognize = await recognizer(layout, language);
    const output = await PDFLib.PDFDocument.create();
    const font = await output.embedFont(PDFLib.StandardFonts.Helvetica);
    const results = [];
    let count = 0,
      low = 0,
      total = 0;
    for (const number of picks) {
      postMessage({
        progress: 'Reading page ' + number + ' · ' + (results.length + 1) + ' of ' + picks.length,
      });
      let blob;
      if (source) {
        const res = await fetch('/scan-page/' + item.id + '/' + (number - 1) + '/full', {
          cache: 'no-store',
        });
        if (!res.ok) throw Error('Cannot render this page. Choose a local PDF.');
        blob = await res.blob();
      } else blob = new Blob([bytes]);
      const canvas = await render(blob, turn);
      const { text, words } = await recognize(canvas);
      results.push(text);
      count += words.length;
      low += words.filter((row) => Number(row[10]) < 65).length;
      if (count > 30000) throw Error('Choose fewer pages.');
      const jpeg = await canvas.convertToBlob({ type: 'image/jpeg', quality: 0.93 });
      if (receipt) {
        if (!count) throw Error('No words found. Try a clearer upright receipt.');
        self.postMessage({ preview: jpeg, text, count, low, empty: 0 });
        return;
      }
      if ((total += jpeg.size) > 24 * 1048576) throw Error('Choose fewer pages or smaller scans.');
      const picture = await output.embedJpg(await jpeg.arrayBuffer());
      let pw = canvas.width / 3,
        ph = canvas.height / 3;
      if (source) {
        const original = source.getPage(number - 1);
        const box = original.getCropBox();
        [pw, ph] =
          (original.getRotation().angle + turn) % 180
            ? [box.height, box.width]
            : [box.width, box.height];
      }
      const page = output.addPage([pw, ph]);
      page.drawImage(picture, { width: pw, height: ph });
      layer(page, font, words, pw / canvas.width, ph / canvas.height);
      canvas.width = canvas.height = 1;
    }
    if (!count) throw Error('No words found. Try a clearer upright scan or another layout.');
    const pdf = await output.save();
    const empty = results.filter((t) => !t).length;
    self.postMessage({ pdf, text: results.join('\n\n'), count, low, empty }, [pdf.buffer]);
  } catch (e) {
    self.postMessage({
      error: String(e.message || 'Cannot recognize this scan. Try a smaller file.').slice(0, 180),
    });
  }
};
