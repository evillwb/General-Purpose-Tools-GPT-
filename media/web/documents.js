export function documents({ $, el, block, btn, text, sizes, visible }) {
  const api = window.HubFiles;
  if (!api) return null;
  const nav = document.querySelector('nav');
  nav.classList.add('with-files');
  nav.append(el('button', { id: 'documents' }, 'Files & PDF'));
  const root = block('stack docs');
  const prompt = text('small', '');
  prompt.setAttribute('role', 'status');
  const buttons = block('row doc-actions');
  const entries = block('stack');
  const actions = block('stack');
  const toolbar = block('box stack docs-source', buttons, prompt);
  root.append(toolbar, entries, actions);
  let items = [],
    state = {},
    mode = 'pdf',
    worker = null,
    raw = '',
    error = '',
    progress = '';
  const query = el('input', { type: 'search', placeholder: 'Filter by file name' });
  const zipTitle = el('input', { maxLength: 64, placeholder: 'Files' });
  const title = el('input', { maxLength: 64, placeholder: 'Combined' });
  const prefix = el('input', { maxLength: 40, placeholder: 'Keep original names' });
  const format = el(
    'select',
    {},
    el('option', { value: 'pdf' }, 'One PDF'),
    el('option', { value: 'zip' }, 'One PDF per page · ZIP'),
  );
  const filtered = () =>
    items.filter((x) =>
      mode === 'pdf' ? x.pdf : x.name.toLowerCase().includes(query.value.trim().toLowerCase()),
    );
  const checked = () => filtered().filter((x) => x.checked);
  function problem(msg) {
    error = msg;
    prompt.textContent = error;
    if (msg) prompt.scrollIntoView({ block: 'center' });
  }
  function update(force = false) {
    if (worker || !visible()) return;
    const now = api.status();
    if (!force && raw === now) return;
    raw = now;
    state = JSON.parse(now);
    const incoming = new Map(state.items.map((x) => [x.id, x]));
    items = items.filter((x) => incoming.has(x.id));
    const old = new Set(items.map((x) => x.id));
    for (const entry of state.items)
      if (!old.has(entry.id)) items.push({ ...entry, range: '', rotation: 0, checked: true });
    draw();
  }
  function run(fn) {
    error = '';
    const message = fn();
    if (message) problem(message);
    else update(true);
  }
  function move(item, delta) {
    const page = filtered();
    const other = page[page.indexOf(item) + delta];
    if (!other) return;
    const i = items.indexOf(item),
      j = items.indexOf(other);
    [items[i], items[j]] = [items[j], items[i]];
    list();
  }
  function row(item, index, count) {
    const box = el('input', { type: 'checkbox', checked: item.checked });
    box.onchange = () => {
      item.checked = box.checked;
      outputs();
    };
    const detail = [
      item.size >= 0 ? sizes(item.size) : 'Unknown size',
      item.pages ? item.pages + (item.pages === 1 ? ' page' : ' pages') : '',
    ]
      .filter(Boolean)
      .join(' · ');
    const label = el(
      'label',
      { className: 'row net-toggle' },
      box,
      block('grow', text('strong', item.name), text('small', detail)),
    );
    const card = block('box stack', label);
    if (mode === 'pdf') {
      const range = el('input', { value: item.range, maxLength: 1500, placeholder: 'All pages' });
      range.oninput = () => {
        item.range = range.value;
      };
      const angle = el(
        'select',
        {},
        [0, 90, 180, 270].map((n) => el('option', { value: n, selected: item.rotation === n }, n + '°')),
      );
      angle.onchange = () => {
        item.rotation = +angle.value;
      };
      const up = btn('↑ Up', () => move(item, -1)),
        down = btn('↓ Down', () => move(item, 1));
      up.disabled = !index;
      down.disabled = index === count - 1;
      card.append(
        block('doc-options', el('label', {}, 'Pages', range), el('label', {}, 'Rotate', angle)),
        block(
          'row',
          up,
          down,
          btn('Remove', () => run(() => api.remove(item.id))),
        ),
      );
    }
    return card;
  }
  function outputs() {
    const selection = checked();
    const count = selection.length;
    const size = selection.reduce((total, x) => total + Math.max(0, x.size), 0);
    const stats =
      count + ' selected · ' + (selection.some((x) => x.size < 0) ? 'Size unknown' : sizes(size));
    $('stats').textContent = stats;
    actions.replaceChildren();
    if (!count) return;
    function operate(kind, name) {
      run(() => api.files(kind, JSON.stringify(selection.map((x) => x.id)), name));
      toolbar.scrollIntoView({ block: 'start' });
    }
    const summary = text('strong', stats);
    if (mode === 'pdf') {
      title.placeholder = 'Combined';
      actions.append(
        block(
          'box stack',
          summary,
          el('label', {}, 'Export as', format),
          el('label', {}, 'Output name', title),
          text(
            'small',
            'Up to 64 MB and 500 pages, or 50 separate pages. Forms and signatures may lose functionality.',
          ),
          btn('Create PDF output', () => create(selection, size), 'primary'),
        ),
      );
    } else {
      actions.append(
        block(
          'box stack',
          summary,
          count === 1 ? btn('Save As', () => operate('save', '')) : null,
          el('label', {}, 'ZIP name', zipTitle),
          btn('Create ZIP', () => operate('zip', zipTitle.value.trim() || 'Files'), 'primary'),
          el('label', {}, 'Copy name prefix (optional)', prefix),
          text(
            'small',
            'A prefix numbers new copies, such as Trip-001.jpg. Your originals stay unchanged.',
          ),
          btn('Copy to folder', () => operate('copy', prefix.value)),
        ),
      );
    }
  }
  function list() {
    const page = filtered();
    const all = page.every((x) => x.checked);
    const toggle = btn(all ? 'Select none' : 'Select all', () => {
      for (const x of page) x.checked = !all;
      list();
    });
    const rows = page.map((x, i) => row(x, i, page.length));
    entries.replaceChildren();
    if (page.length)
      entries.append(
        block(
          'row',
          text('strong', page.length + (page.length === 1 ? ' file' : ' files')),
          toggle,
          btn('Sort A–Z', () => {
            items.sort((x, y) => x.name.localeCompare(y.name, undefined, { numeric: true }));
            list();
          }),
        ),
        ...(page.length > 4
          ? [btn('Go to output', () => actions.scrollIntoView({ block: 'start' }))]
          : []),
        ...rows,
      );
    else if (items.length)
      entries.append(
        text(
          'p',
          mode === 'pdf' ? 'No PDFs selected. Switch to Files to see all items.' : 'No matching files.',
        ),
      );
    outputs();
  }
  query.oninput = list;
  function draw() {
    buttons.replaceChildren();
    entries.replaceChildren();
    actions.replaceChildren();
    toolbar.replaceChildren(buttons, prompt);
    prompt.textContent = error || progress || state.message || '';
    if (worker || state.state !== 'idle') {
      if (worker || ['working', 'building'].includes(state.state))
        buttons.append(
          btn(
            'Cancel',
            () => {
              stopWorker();
              api.cancel();
              update(true);
            },
            'bad',
          ),
        );
      if (state.state === 'ready') {
        toolbar.prepend(text('strong', state.name));
        buttons.append(
          btn('Save As', () => run(() => api.save()), 'primary'),
          btn('Discard', () => run(() => api.cancel())),
        );
      }
      return;
    }
    const tabs = block('row doc-switch');
    for (const [value, label] of [
      ['pdf', 'PDF tools'],
      ['files', 'Files'],
    ]) {
      const b = btn(label, () => {
        mode = value;
        error = '';
        draw();
      });
      b.setAttribute('aria-pressed', mode === value);
      tabs.append(b);
    }
    const pdf = mode === 'pdf';
    toolbar.prepend(
      tabs,
      text('h2', pdf ? 'Organize PDF pages' : 'Organize files'),
      text(
        'small',
        pdf
          ? 'Merge or extract pages in list order. Enter ranges like 1, 3-5 or 5-2 for reverse order.'
          : 'Choose files or a folder’s top level. Only checked, visible files are included. Up to 200 files.',
      ),
    );
    buttons.append(
      btn(pdf ? 'Add PDFs' : 'Add files', () => run(() => api.pick(pdf ? 'pdf' : 'files')), 'primary'),
    );
    if (!pdf) buttons.append(btn('Add folder', () => run(() => api.pick('folder'))));
    if (pdf && filtered().length)
      buttons.append(
        btn('Count pages', () => {
          const docs = checked();
          if (!docs.length) return problem('Select at least one PDF.');
          create(
            docs,
            docs.reduce((n, x) => n + Math.max(0, x.size), 0),
            true,
          );
        }),
      );
    if (items.length)
      buttons.append(
        btn('Clear list', () => {
          if (
            confirm(
              'Clear the selection and page settings for both tools? The files will stay in place.',
            )
          ) {
            query.value = prefix.value = title.value = zipTitle.value = '';
            format.value = 'pdf';
            run(() => api.remove('*'));
          }
        }),
      );
    if (state.share) toolbar.append(btn('Share saved copy', () => api.share()));
    if (items.length && !pdf) toolbar.append(query);
    list();
  }
  function stopWorker() {
    worker?.terminate();
    worker = null;
    progress = '';
  }
  function create(selection, size, countOnly = false) {
    if (size > 64 * 1024 * 1024) return problem('Select up to 64 MB of PDFs.');
    const split = format.value === 'zip';
    const fail = (msg) => {
      stopWorker();
      api.cancel();
      error = msg;
      update(true);
    };
    try {
      error = '';
      if (!countOnly && !api.begin(title.value.trim() || 'Combined', split))
        return problem('Unable to start. Check free space.');
      worker = new Worker('/documents-worker.js');
      progress = 'Preparing pages…';
      draw();
      toolbar.scrollIntoView({ block: 'start' });
      worker.onerror = () => fail('Unable to process this selection. Try a smaller file.');
      worker.onmessage = ({ data, target }) => {
        if (target !== worker) return;
        if (data.error) return fail(data.error);
        if (data.progress) prompt.textContent = progress = data.progress;
        if (data.id) selection.find((x) => x.id === data.id).pages = data.count;
        if (data.chunk) {
          if (!api.append(data.chunk, data.first))
            return fail('Check free space or choose fewer pages.');
          worker.postMessage('next');
        }
        if (data.done) {
          stopWorker();
          if (!countOnly) api.finish();
          update(true);
        }
      };
      worker.postMessage({ items: selection, split, countOnly });
    } catch (e) {
      fail('Could not open the PDF tools.');
    }
  }
  setInterval(() => {
    if (state.state !== 'idle') update();
  }, 500);
  return {
    render() {
      $('content').append(root);
      if (!worker) update(true);
    },
  };
}
