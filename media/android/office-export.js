import { zipSync, strToU8 } from 'fflate';
import PptxGenJS from 'pptxgenjs';

function pages(range, n, limit) {
  const picks = [];
  for (const token of (range.trim() || '1-' + n).split(',')) {
    const match = token.trim().match(/^(\d+)(?:\s*-\s*(\d+))?$/);
    if (!match) throw Error('Enter pages like 1, 3-5.');
    const first = Number(match[1]),
      last = Number(match[2] || first);
    if (first < 1 || last < first || last > n)
      throw Error('Choose increasing ranges within pages 1 to ' + n + '.');
    if (picks.length + last - first + 1 > limit) throw Error('Choose up to ' + limit + ' pages.');
    for (let i = first; i <= last; i++) picks.push(i);
  }
  return picks;
}
const xml = (s) =>
  s
    .replace(/[^\u0009\u000A\u000D\u0020-\uD7FF\uE000-\uFFFD\u{10000}-\u{10FFFF}]/gu, '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
const office = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships';
const contentType = 'application/vnd.openxmlformats-officedocument.';
function relationships(type, paths) {
  return (
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
    paths
      .map(
        (path, i) =>
          '<Relationship Id="rId' +
          (i + 1) +
          '" Target="' +
          path +
          '" Type="' +
          office +
          '/' +
          type +
          '"/>',
      )
      .join('') +
    '</Relationships>'
  );
}
function packageFiles(path, kind, body, parts = {}, extra = '') {
  const types =
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/' +
    path +
    '" ContentType="' +
    contentType +
    kind +
    '.main+xml"/>' +
    extra +
    '</Types>';
  return zipSync(
    {
      '[Content_Types].xml': strToU8(types),
      '_rels/.rels': strToU8(relationships('officeDocument', [path])),
      [path]: strToU8(body),
      ...parts,
    },
    { level: 4 },
  );
}
function word(pages) {
  const paragraphs = pages
    .map(({ rows }) =>
      rows
        .map(
          (row) => '<w:p><w:r><w:t xml:space="preserve">' + xml(row.join('    ')) + '</w:t></w:r></w:p>',
        )
        .join(''),
    )
    .join('<w:p><w:r><w:br w:type="page"/></w:r></w:p>');
  return packageFiles(
    'word/document.xml',
    'wordprocessingml.document',
    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' +
      paragraphs +
      '<w:sectPr/></w:body></w:document>',
  );
}
function excel(pages) {
  const ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main';
  let sheets = '',
    types = '';
  const files = {},
    paths = [];
  pages.forEach(({ rows, page }, i) => {
    const n = i + 1,
      path = 'worksheets/sheet' + n + '.xml';
    paths.push(path);
    types +=
      '<Override PartName="/xl/' +
      path +
      '" ContentType="' +
      contentType +
      'spreadsheetml.worksheet+xml"/>';
    sheets += '<sheet name="' + n + ' - Page ' + page + '" sheetId="' + n + '" r:id="rId' + n + '"/>';
    // Use only literal strings, even when a cell begins with a formula character.
    const data = rows
      .map(
        (row, r) =>
          '<row r="' +
          (r + 1) +
          '">' +
          row
            .map(
              (value) => '<c t="inlineStr"><is><t xml:space="preserve">' + xml(value) + '</t></is></c>',
            )
            .join('') +
          '</row>',
      )
      .join('');
    files['xl/' + path] = strToU8(
      '<worksheet xmlns="' +
        ns +
        '"><cols><col min="1" max="256" width="22" customWidth="1"/></cols><sheetData>' +
        data +
        '</sheetData></worksheet>',
    );
  });
  files['xl/_rels/workbook.xml.rels'] = strToU8(relationships('worksheet', paths));
  return packageFiles(
    'xl/workbook.xml',
    'spreadsheetml.sheet',
    '<workbook xmlns="' + ns + '" xmlns:r="' + office + '"><sheets>' + sheets + '</sheets></workbook>',
    files,
    types,
  );
}
function lines(items, spreadsheet) {
  const rows = [],
    starts = [];
  let y, x;
  for (const item of items) {
    const value = item.str?.trim();
    if (!value) continue;
    const [, , , , left, top] = item.transform;
    const h = Math.max(1, item.height);
    if (y === undefined || Math.abs(y - top) > Math.max(2, h * 0.4)) {
      rows.push([value]);
      starts.push([left]);
      y = top;
    } else {
      const row = rows.at(-1);
      if (left - x > h * 0.8) {
        row.push(value);
        starts.at(-1).push(left);
      } else row[row.length - 1] += (left - x > h * 0.12 ? ' ' : '') + value;
    }
    x = left + item.width;
  }
  if (!spreadsheet || !rows.length) return rows;
  // Estimate column positions from the widest row. Leave a gap for missing cells
  // when the remaining cells line up with a later column.
  const anchors = starts.reduce((a, b) => (b.length > a.length ? b : a));
  if (anchors.length > 256) throw Error('Too many columns. Try a different page.');
  let padded = 0;
  return rows.map((row, i) => {
    if (row.length === anchors.length) return row;
    const result = [];
    for (const [j, value] of row.entries()) {
      const left = starts[i][j];
      while (
        result.length + row.length - j < anchors.length &&
        Math.abs(anchors[result.length + 1] - left) < Math.abs(anchors[result.length] - left)
      ) {
        if (++padded > 100000) throw Error('Too many empty cells. Choose a smaller table.');
        result.push('');
      }
      result.push(value);
    }
    return result;
  });
}
async function slides(id, picks) {
  const deck = new PptxGenJS();
  deck.layout = 'LAYOUT_WIDE';
  deck.author = 'GPT Hub';
  const width = 40 / 3,
    height = 7.5;
  let bytes = 0;
  for (const page of picks) {
    postMessage({ progress: 'Rendering slide ' + page + '…' });
    const res = await fetch('/slide/' + id + '/' + (page - 1) + '/full', { cache: 'no-store' });
    if (!res.ok) throw Error('Cannot render page ' + page + '. Try a local PDF.');
    const blob = await res.blob();
    if ((bytes += blob.size) > 40 * 1048576) throw Error('Choose fewer slides.');
    const bitmap = await createImageBitmap(blob);
    const scale = Math.min(width / bitmap.width, height / bitmap.height);
    const w = bitmap.width * scale,
      h = bitmap.height * scale;
    bitmap.close();
    deck.addSlide().addImage({
      data: new FileReaderSync().readAsDataURL(blob),
      x: (width - w) / 2,
      y: (height - h) / 2,
      w,
      h,
    });
  }
  return new Uint8Array(await deck.write({ outputType: 'arraybuffer' }));
}
export async function fromPDF(data, { id, range, ext }) {
  if (ext === 'pptx') {
    const doc = await PDFLib.PDFDocument.load(data, { updateMetadata: false });
    const picks = pages(range, doc.getPageCount(), 30);
    return [await slides(id, picks), picks.length + ' image slides'];
  }
  importScripts('/text-reader.js');
  const pdf = await openTextPDF(data);
  const output = [];
  let chars = 0,
    cells = 0;
  try {
    const picks = pages(range, pdf.numPages, 100);
    for (const page of picks) {
      postMessage({ progress: 'Extracting page ' + page + ' of ' + pdf.numPages + '…' });
      const source = await pdf.getPage(page);
      const { items } = await source.getTextContent();
      const rows = lines(items, ext === 'xlsx');
      source.cleanup();
      for (const row of rows) {
        cells += row.length;
        for (const value of row) chars += value.length;
        if (row.length > 256 || cells > 100000 || chars > 1000000 || row.some((s) => s.length > 32767))
          throw Error('Too much text. Choose a smaller page range.');
      }
      output.push({ page, rows });
    }
  } finally {
    await pdf.loadingTask.destroy();
  }
  if (!chars) throw Error('No selectable text found. Scanned pages need OCR.');
  const empty = output.filter((p) => !p.rows.length).length;
  const summary =
    output.length +
    ' pages · ' +
    chars +
    ' characters' +
    (empty ? ' · ' + empty + ' pages had no text' : '');
  if (ext === 'docx') return [word(output), summary];
  if (ext === 'xlsx') return [excel(output), summary];
  // Keep source text literal, including links and embedded HTML.
  const md = output
    .map(
      ({ page, rows }) =>
        '## Page ' +
        page +
        '\n\n' +
        rows
          .map((row) => row.join('    ').replace(/[!"#$%&'()*+,\-./:;<=>?@[\\\]^_`{|}~]/g, '\\$&'))
          .join('  \n'),
    )
    .join('\n\n');
  return [strToU8(md + '\n'), summary];
}
