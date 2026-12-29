export const formats = {
  'pdf-to-word': [
    'PDF',
    'docx',
    'Reflow selectable PDF text into editable paragraphs. Images and complex layouts are omitted.',
  ],
  'pdf-to-excel': [
    'PDF',
    'xlsx',
    'Group selectable text into rows and estimate columns from spacing. Check cells before using the data.',
  ],
  'pdf-to-powerpoint': [
    'PDF',
    'pptx',
    'One image per slide, including scans. Slide text is not editable.',
  ],
  'pdf-to-markdown': [
    'PDF',
    'md',
    'Save selectable text as Markdown with headings for each page. Scans need OCR first.',
  ],
  'word-to-pdf': [
    'DOCX',
    'pdf',
    'Reflow document paragraphs as PDF. Images, headers, comments and styling are omitted.',
  ],
  'powerpoint-to-pdf': [
    'PPTX',
    'pdf',
    'Export visible slide text as PDF notes. Images, layout and speaker notes are omitted.',
  ],
  'excel-to-pdf': [
    'XLSX',
    'pdf',
    'Export visible rows as text. Uses saved values without recalculating formulas or applying cell formats.',
  ],
  'html-to-pdf': [
    'HTML',
    'pdf',
    'Reflow text from a saved UTF-8 HTML file. Scripts, styling and external resources are ignored.',
  ],
};
export function office({ $, el, block, text, btn, sizes }) {
  const api = window.HubOffice;
  const root = block('stack docs');
  const mode = el(
    'select',
    {},
    Object.entries(formats).map(([id, [input, output]]) =>
      el('option', { value: id }, input + ' → ' + output.toUpperCase()),
    ),
  );
  const help = text('small', ''),
    status = text('p', ''),
    source = block('stack'),
    actions = block('row');
  const range = el('input', { placeholder: 'All pages', maxLength: 500 });
  const pages = el('label', {}, 'Pages', range);
  const title = el('input', { maxLength: 64, placeholder: 'Converted' });
  const label = el('label', {}, 'Output name', title);
  const selector = el('label', {}, 'Conversion', mode);
  const form = block('box stack', selector, help, source, pages, label, status, actions);
  status.setAttribute('role', 'status');
  root.append(form);
  let worker,
    timer,
    summary = '',
    active = '',
    message = '';
  function draw() {
    clearTimeout(timer);
    if (worker) return;
    const s = JSON.parse(api.status());
    const [kind, ext, description] = formats[mode.value];
    const pdf = kind === 'PDF',
      item = s.items[0];
    const idle = s.state === 'idle';
    mode.disabled = !idle;
    help.textContent = description;
    pages.hidden = !idle || !pdf;
    label.hidden = !idle;
    source.replaceChildren();
    actions.replaceChildren();
    status.textContent = message || s.message || '';
    if (s.state === 'ready') {
      source.append(text('strong', s.name + ' · ' + sizes(s.bytes)), text('small', summary));
      actions.append(
        btn(
          'Save As',
          () => {
            api.save();
            draw();
          },
          'primary',
        ),
        btn('Discard', () => {
          api.cancel();
          draw();
        }),
      );
      return;
    }
    if (!idle) {
      timer = setTimeout(draw, 400);
      return;
    }
    if (item?.id !== active) {
      active = item?.id;
      title.value = item ? item.name.replace(/\.[^.]+$/, '').slice(0, 52) + '-converted' : '';
      range.value = '';
    }
    if (item)
      source.append(
        text('strong', item.name),
        text('small', item.size < 0 ? 'Size unknown' : sizes(item.size)),
      );
    const choose = btn(item ? 'Change file' : 'Choose ' + kind, () => {
      message = '';
      api.pick(pdf ? 'office-pdf' : 'office');
      draw();
    });
    source.append(
      block(
        'row',
        choose,
        item
          ? btn('Remove', () => {
              message = '';
              api.remove('*');
              draw();
            })
          : null,
      ),
    );
    source.append(
      text(
        'small',
        pdf
          ? 'Up to 32 MiB. Enter pages like 1, 3-5. ' +
              (ext === 'pptx' ? 'Maximum 30 slides.' : 'Maximum 100 pages.')
          : 'Choose a local ' + kind + ' file up to 16 MiB. Export is text only.',
      ),
    );
    if (item) {
      const match = pdf
        ? item.pdf
        : kind === 'HTML'
          ? /\.html?$/i.test(item.name)
          : item.name.toLowerCase().endsWith('.' + kind.toLowerCase());
      if (!match) status.textContent = 'Choose a ' + kind + ' file for this conversion.';
      else if (item.size > (pdf ? 32 : 16) * 1048576)
        status.textContent = 'File too large. Choose a smaller file.';
      else actions.append(btn('Convert on phone', () => start(item, ext), 'primary'));
    }
    if (s.share) actions.append(btn('Share saved copy', () => api.share()));
  }
  function start(item, ext) {
    message = summary = '';
    if (!api.beginAsset(title.value.trim() || 'Converted', ext, false)) {
      message = 'Check storage and try again.';
      draw();
      return;
    }
    draw();
    clearTimeout(timer);
    const fail = (reason) => {
      worker?.terminate();
      worker = null;
      api.cancel();
      message = reason;
      draw();
    };
    try {
      worker = new Worker('/office-worker.js');
      actions.replaceChildren(btn('Cancel', () => fail('Conversion canceled.'), 'bad'));
      status.textContent = 'Reading file…';
      worker.onerror = () =>
        fail('Conversion unavailable. Update Android System WebView or try a smaller file.');
      worker.onmessage = ({ target, data }) => {
        if (worker !== target) return;
        if (data.error) return fail(data.error);
        if (data.progress) status.textContent = data.progress;
        if (data.chunk) {
          if (!api.append(data.chunk, data.first)) return fail('Output too large or storage full.');
          worker.postMessage('next');
        }
        if (data.done) {
          worker.terminate();
          worker = null;
          summary = data.done;
          api.finish();
          draw();
        }
      };
      worker.postMessage({ id: item.id, kind: formats[mode.value][0], ext, range: range.value });
    } catch {
      fail('Unable to open converter.');
    }
  }
  mode.onchange = () => {
    message = '';
    draw();
  };
  return {
    select(id) {
      if (!worker && JSON.parse(api.status()).state === 'idle') {
        mode.value = id;
        message = '';
      }
    },
    render() {
      $('stats').textContent = 'Selected files · Offline';
      $('content').append(root);
      draw();
    },
  };
}
