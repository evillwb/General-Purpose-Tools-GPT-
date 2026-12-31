// Receipt suggestions are local heuristics. The user reviews the fields before CSV export.
function suggest(text) {
  const lines = text
    .split(/\n/)
    .map((s) => s.trim())
    .filter(Boolean);
  const total = lines
    .filter(
      (s) => /\b(?:total|amount due|balance due)\b/i.test(s) && !/(?:sub[ -]?total|tax total)/i.test(s),
    )
    .at(-1);
  return [
    lines[0] || '',
    text.match(/\b\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}\b/)?.[0] || '',
    total?.match(/-?\d[\d,.]*[.,]\d{2}\b/g)?.at(-1) || '',
    total?.match(/\b(?:USD|EUR|GBP|INR|AUD|CAD|PHP|MYR|SGD)\b/i)?.[0]?.toUpperCase() || '',
  ];
}
function csv(values) {
  const quote = (value) => {
    const s = value.trim();
    const literal = /^[=+@\-]/.test(s) ? "'" + s : s;
    return '"' + literal.replaceAll('"', '""') + '"';
  };
  return 'Merchant,Date,Total,Currency\r\n' + values.map(quote).join(',') + '\r\n';
}
export function scans({ $, el, block, text, btn, sizes }) {
  const api = window.HubScans;
  const root = block('stack docs scan-panel'),
    status = text('p', ''),
    body = block('stack'),
    actions = block('row');
  status.setAttribute('role', 'status');
  const field = (name, input) => el('label', {}, name, input);
  const title = el('input', { maxLength: 64, placeholder: 'Scan' });
  const range = el('input', { placeholder: 'All pages', maxLength: 200 });
  const language = el(
    'select',
    {},
    ...Object.entries({
      eng: 'English',
      'msa+eng': 'Malay + English',
      'chi_sim+eng': '简体中文 + English',
    }).map(([value, label]) => el('option', { value }, label)),
  );
  language.value = localStorage.getItem('hub-ocr') || 'eng';
  language.onchange = () => localStorage.setItem('hub-ocr', language.value);
  const layout = el(
    'select',
    {},
    el('option', { value: 'auto' }, 'Auto · document'),
    el('option', { value: 'block' }, 'Single block · receipt'),
  );
  const angle = el(
    'select',
    {},
    [0, 90, 180, 270].map((a) => el('option', { value: a }, a + '°')),
  );
  const words = el('textarea', { rows: 7, spellcheck: false, autocomplete: 'off' });
  const labels = ['Merchant', 'Date', 'Total', 'Currency'];
  const inputs = labels.map((_, i) =>
    el('input', { maxLength: i === 0 ? 120 : 32, autocomplete: 'off' }),
  );
  const head = text('h2', '');
  const original = el('img', { alt: 'Receipt for review' });
  const reference = block('receipt-source', original);
  function release() {
    if (original.hasAttribute('src')) URL.revokeObjectURL(original.src);
    original.removeAttribute('src');
    report = null;
  }
  root.append(block('box stack', head, body, status, actions));
  let receipt = false,
    worker,
    timer,
    report,
    writing = false,
    active;
  function reset() {
    release();
    words.value = '';
    for (const input of inputs) input.value = '';
    range.value = receipt ? '1' : '';
    angle.value = '0';
    layout.value = receipt ? 'block' : 'auto';
  }
  function draw(message) {
    clearTimeout(timer);
    if (worker || writing) return;
    head.textContent = receipt ? 'Read receipt' : 'Searchable scans';
    const s = JSON.parse(api.status()),
      item = s.items[0];
    body.replaceChildren();
    actions.replaceChildren();
    status.textContent = message ?? s.message ?? '';
    if (s.state === 'ready') {
      body.append(text('strong', s.name + ' · ' + sizes(s.bytes)));
      actions.append(
        btn(
          'Save As',
          () => {
            api.save();
            draw();
          },
          'primary',
        ),
        btn('Back to review', () => {
          api.cancel();
          draw('');
        }),
      );
      return;
    }
    if (s.state !== 'idle') {
      timer = setTimeout(() => draw(), 400);
      return;
    }
    if (item?.id !== active) {
      active = item?.id;
      reset();
      title.value = item
        ? item.name.replace(/\.[^.]+$/, '').slice(0, 49) + (receipt ? '-receipt' : '-ocr')
        : '';
    }
    if (report) {
      body.append(
        text(
          'small',
          report.count +
            ' words · ' +
            report.low +
            ' low confidence' +
            (report.empty ? ' · ' + report.empty + ' pages without text' : ''),
        ),
        field('Recognized text', words),
      );
      if (receipt) {
        body.append(
          reference,
          text(
            'small',
            'Check suggested values against your receipt. Only these four fields are saved to CSV.',
          ),
          ...inputs.map((input, i) => field(labels[i], input)),
        );
      } else
        body.append(
          text(
            'small',
            'Use TXT for Chinese characters. The PDF text layer supports Latin characters only. Corrections apply to TXT only. The PDF keeps the original OCR positions and text over flattened page images. Links and interactive fields are lost.',
          ),
        );
      body.append(field('Output name', title));
      actions.append(
        btn(
          receipt ? 'Prepare CSV' : 'Prepare searchable PDF',
          () => save(receipt ? 'csv' : 'pdf'),
          'primary',
        ),
        btn('Prepare TXT', () => save('txt')),
        btn('Rescan', () => {
          release();
          draw('');
        }),
      );
    } else {
      body.append(
        text(
          'small',
          'Printed English, Malay or Simplified Chinese · PDF, JPG, PNG or WebP up to 32 MiB. Use a clear upright scan. Recognition runs entirely on this phone.',
        ),
      );
      if (item) body.append(text('strong', item.name));
      body.append(
        btn(item ? 'Change file' : 'Choose scan', () => {
          api.pick('scan');
          draw();
        }),
      );
      if (item) {
        if (item.pdf)
          body.append(field(receipt ? 'Page number' : 'Pages · up to 10, e.g. 1, 3-5', range));
        body.append(
          block(
            'cut-grid',
            field('Language', language),
            field('Layout', layout),
            field('Rotation', angle),
          ),
        );
        if (item.size > 32 * 1048576) status.textContent = 'Choose a smaller scan.';
        else if (!item.pdf && !/\.(jpe?g|png|webp)$/i.test(item.name))
          status.textContent = 'Choose a PDF, JPG, PNG or WebP.';
        else actions.append(btn('Read text', () => start(item), 'primary'));
      }
    }
    if (s.share) actions.append(btn('Share saved copy', () => api.share()));
    if (item)
      actions.append(
        btn(report ? 'Clear scan' : 'Remove', () => {
          api.remove('*');
          reset();
          draw('');
        }),
      );
  }
  function start(item) {
    const stop = (msg) => {
      worker?.terminate();
      worker = null;
      draw(msg);
    };
    status.textContent = 'Opening scan…';
    body.replaceChildren();
    actions.replaceChildren(btn('Cancel', () => stop('Canceled.'), 'bad'));
    try {
      worker = new Worker('/scan-worker.js');
      worker.onerror = (event) => {
        // A canceled worker can still report a late script-loading error.
        if (event.target !== worker) {
          event.preventDefault();
          return;
        }
        stop('OCR unavailable. Check Android System WebView and try again.');
      };
      worker.onmessage = ({ target, data }) => {
        if (target !== worker) return;
        if (data.error) return stop(data.error);
        if (data.progress) {
          status.textContent = data.progress;
          return;
        }
        report = data;
        if (data.preview) original.src = URL.createObjectURL(data.preview);
        words.value = data.text;
        const values = suggest(data.text);
        inputs.forEach((input, i) => (input.value = values[i].slice(0, input.maxLength)));
        stop('Review recognition errors before sharing.');
      };
      worker.postMessage({
        item,
        receipt,
        range: range.value,
        layout: layout.value,
        language: language.value,
        turn: +angle.value,
      });
    } catch {
      stop('Failed to start OCR.');
    }
  }
  async function save(ext) {
    const bytes =
      ext === 'pdf'
        ? report.pdf
        : new TextEncoder().encode(ext === 'csv' ? csv(inputs.map((n) => n.value)) : words.value.trim());
    if (!bytes.length) {
      status.textContent = 'Enter text before saving.';
      return;
    }
    if (!api.beginAsset(title.value.trim() || 'Scan', ext, false)) {
      status.textContent = 'Check storage and try again.';
      return;
    }
    writing = true;
    body.replaceChildren();
    actions.replaceChildren();
    status.textContent = 'Preparing copy…';
    try {
      for (let i = 0; i < bytes.length; i += 196608) {
        let raw = '';
        const end = Math.min(bytes.length, i + 196608);
        for (let k = i; k < end; k += 16384)
          raw += String.fromCharCode(...bytes.subarray(k, Math.min(k + 16384, end)));
        if (!api.append(btoa(raw), i === 0)) throw Error();
        await new Promise((resolve) => setTimeout(resolve, 0));
      }
      api.finish();
    } catch {
      api.cancel();
    } finally {
      writing = false;
      draw();
    }
  }
  return {
    select(id) {
      if (worker || writing || JSON.parse(api.status()).state !== 'idle') return;
      const next = id === 'receipt';
      if (next !== receipt) {
        if (report && !confirm('Switch scan tools and discard the current review?')) return false;
        receipt = next;
        reset();
        active = null;
      }
    },
    render() {
      $('stats').textContent = 'OCR · Offline';
      $('content').append(root);
      draw();
    },
  };
}
