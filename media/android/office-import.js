import { Unzip, UnzipInflate } from 'fflate';
import { SaxesParser } from 'saxes';
import { Parser } from 'htmlparser2';

// Read only text-bearing XML and the relationships that define sheet/slide order.
// Bound expanded bytes as they arrive, independent of sizes claimed in the ZIP.
function parts(data) {
  const files = new Map();
  let count = 0,
    expanded = 0;
  const unzip = new Unzip((file) => {
    if (++count > 2000) throw Error('Too many parts in this document.');
    if (
      !/^(word\/document\.xml|xl\/(workbook\.xml|_rels\/workbook\.xml\.rels|sharedStrings\.xml|worksheets\/sheet\d+\.xml)|ppt\/(presentation\.xml|_rels\/presentation\.xml\.rels|slides\/slide\d+\.xml))$/.test(
        file.name,
      )
    )
      return;
    const decode = new TextDecoder('utf-8', { fatal: true });
    let value = '';
    file.ondata = (err, chunk, last) => {
      if (err) throw err;
      if ((expanded += chunk.length) > 16 * 1048576) throw Error('Expanded text exceeds 16 MiB.');
      value += decode.decode(chunk, { stream: !last });
      if (last) files.set(file.name, value);
    };
    file.start();
  });
  unzip.register(UnzipInflate);
  for (let i = 0; i < data.length; i += 4096)
    unzip.push(data.subarray(i, i + 4096), i + 4096 >= data.length);
  return files;
}
function parse(xml, { open, text, close }) {
  if (!xml) throw Error('Missing document content. Choose an unencrypted Office file.');
  const reader = new SaxesParser();
  const stack = [];
  reader.on('doctype', () => {
    throw Error('Unsupported XML declaration.');
  });
  reader.on('opentag', (tag) => {
    if (stack.length >= 128) throw Error('Document nesting limit reached.');
    const name = tag.name.split(':').pop();
    stack.push(name);
    open?.(name, tag.attributes);
  });
  reader.on('text', (s) => text?.(stack.at(-1), s));
  reader.on('closetag', () => close?.(stack.pop()));
  reader.write(xml).close();
}
function order(files, excel) {
  const folder = excel ? 'xl' : 'ppt';
  const filename = excel ? 'workbook.xml' : 'presentation.xml';
  const paths = new Map(),
    ordered = [];
  parse(files.get(folder + '/_rels/' + filename + '.rels'), {
    open(name, a) {
      if (name !== 'Relationship' || a.TargetMode === 'External' || !a.Target) return;
      const path = a.Target.startsWith('/') ? a.Target.slice(1) : folder + '/' + a.Target;
      if ((excel ? /^xl\/worksheets\/sheet\d+\.xml$/ : /^ppt\/slides\/slide\d+\.xml$/).test(path))
        paths.set(a.Id, path);
    },
  });
  parse(files.get(folder + '/' + filename), {
    open(name, a) {
      if (name !== (excel ? 'sheet' : 'sldId') || (excel && a.state && a.state !== 'visible')) return;
      const path = paths.get(a['r:id']);
      if (!path) return;
      if (ordered.length >= 100 || ordered.some((item) => item.path === path))
        throw Error('Use at most 100 distinct sheets or slides.');
      ordered.push({ path, name: a.name });
    },
  });
  return ordered;
}
function paragraphs(xml, add) {
  let line = '',
    hidden = false;
  parse(xml, {
    open(tag, a) {
      if (tag === 'sld' && (a.show === '0' || a.show === 'false')) hidden = true;
      if (tag === 'tab') line += '    ';
      if (tag === 'br' || tag === 'cr') {
        add(line);
        line = '';
      }
    },
    text(tag, s) {
      if (tag === 't' && !hidden) line += s;
    },
    close(tag) {
      if (tag === 'p') {
        add(line);
        line = '';
      }
    },
  });
}
function sheets(files, add) {
  const shared = [];
  let entry = '';
  if (files.has('xl/sharedStrings.xml'))
    parse(files.get('xl/sharedStrings.xml'), {
      text(tag, s) {
        if (tag === 't') entry += s;
      },
      close(tag) {
        if (tag === 'si') {
          shared.push(entry);
          entry = '';
        }
      },
    });
  for (const { path, name } of order(files, true)) {
    let hidden = false,
      row = [],
      cell,
      value = '',
      formula = false,
      rowLength = 0;
    const hiddenCols = [];
    add(name, true);
    parse(files.get(path), {
      open(tag, a) {
        if (tag === 'col' && ['1', 'true'].includes(a.hidden)) {
          if (hiddenCols.length >= 1024) throw Error('Too many hidden columns.');
          hiddenCols.push([+a.min, +a.max]);
        }
        if (tag === 'row') {
          hidden = ['1', 'true'].includes(a.hidden);
          rowLength = 0;
          row = [];
        }
        if (tag === 'c') {
          cell = a;
          value = '';
          formula = false;
        }
        if (tag === 'f') formula = true;
      },
      text(tag, s) {
        if (tag === 't' || tag === 'v') value += s;
      },
      close(tag) {
        if (hidden) return;
        if (tag === 'c' && cell) {
          const column = cell.r?.match(/^[A-Z]+/)?.[0] || '';
          const n = [...column].reduce((i, c) => i * 26 + c.charCodeAt(0) - 64, 0);
          if (hiddenCols.some(([min, max]) => n >= min && n <= max)) return;
          if (cell.t === 's') value = shared[Number(value)] || '';
          else if (cell.t === 'b') value = value === '1' ? 'TRUE' : 'FALSE';
          if (formula && !value) value = '[no saved result]';
          if ((rowLength += value.length) > 500000 || row.length >= 16384)
            throw Error('Spreadsheet row is too large.');
          if (value) row.push((column ? column + ': ' : '') + value);
        }
        if (tag === 'row' && row.length) add(row.join('   |   '));
      },
    });
  }
}
function html(data, add) {
  const skip = new Set(['head', 'script', 'style', 'noscript', 'template', 'svg', 'iframe', 'object']);
  const block = new Set([
    'p',
    'section',
    'div',
    'article',
    'h1',
    'h2',
    'h3',
    'h4',
    'h5',
    'h6',
    'br',
    'li',
    'tr',
    'hr',
  ]);
  const hidden = [];
  let line = '';
  function flush() {
    add(line.replace(/\s+/g, ' '));
    line = '';
  }
  const parser = new Parser({
    onopentag(name, attrs) {
      if (hidden.length >= 128) throw Error('HTML nesting limit reached.');
      if (block.has(name)) flush();
      hidden.push(hidden.at(-1) || skip.has(name) || Object.hasOwn(attrs, 'hidden'));
    },
    ontext(s) {
      if (!hidden.at(-1)) line += s;
    },
    onclosetag(name) {
      hidden.pop();
      if (block.has(name)) flush();
      if (name === 'td' || name === 'th') line += '   ';
    },
    onend: flush,
  });
  parser.end(new TextDecoder('utf-8', { fatal: true }).decode(data));
}
export function readText(data, kind) {
  const lines = [];
  let chars = 0;
  function add(value, section = false) {
    value = value?.trim();
    if (!value) return;
    if ((chars += value.length) > 500000 || lines.length >= 15000)
      throw Error('Use a shorter document.');
    lines.push({ value, section });
  }
  if (kind === 'HTML') html(data, add);
  else {
    const files = parts(data);
    if (kind === 'DOCX') paragraphs(files.get('word/document.xml'), add);
    if (kind === 'XLSX') sheets(files, add);
    if (kind === 'PPTX') {
      for (const { path } of order(files, false)) {
        let first = true;
        paragraphs(files.get(path), (s) => {
          if (s.trim()) {
            add(s, first);
            first = false;
          }
        });
      }
    }
  }
  if (!lines.length || (lines.every((x) => x.section) && kind === 'XLSX'))
    throw Error('No readable text found. Images and scans need OCR.');
  return lines;
}
