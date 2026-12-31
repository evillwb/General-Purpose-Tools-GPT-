import { markup } from './markup.js';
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
    el('option', { value: 'protect' }, 'Protect PDF · AES-256'),
    el('option', { value: 'redact' }, 'Redact PDF · permanent'),
    el('option', { value: 'repair' }, 'Repair PDF · rebuild copy'),
    el('option', { value: 'zip' }, 'One PDF per page · ZIP'),
    el('option', { value: 'jpg' }, 'PDF to JPG · ZIP'),
    el('option', { value: 'compact' }, 'Compress · image-only PDF'),
    el('option', { value: 'compare' }, 'Visual comparison PDF'),
    el('option', { value: 'forms' }, 'Fill a PDF form'),
    el('option', { value: 'ink' }, 'Sign or draw on a PDF'),
  );
  const repairing = () => format.value === 'repair';
  const protecting = () => format.value === 'protect';
  const editing = () => ['ink', 'forms', 'redact'].includes(format.value);
  const fixed = () => repairing() || protecting() || editing();
  const secret = (autocomplete = 'new-password') =>
    el('input', {
      type: 'password',
      autocomplete,
      maxLength: 128,
      spellcheck: false,
      autocapitalize: 'none',
    });
  const password = secret(),
    repeat = secret(),
    unlock = secret('off');
  const credentials = block(
    'stack',
    el('label', {}, 'New password', password),
    el('label', {}, 'Confirm password', repeat),
    text('small', 'Use a long, unique password of at least 8 characters. Hub cannot recover it.'),
  );
  const encrypted = el('input', { type: 'checkbox' });
  function forget() {
    password.value = repeat.value = unlock.value = '';
  }
  function validSecret() {
    if (password.value.trim().length < 8 || new TextEncoder().encode(password.value).length > 127) {
      problem('Use at least 8 characters and at most 127 UTF-8 bytes.');
      return false;
    }
    if (password.value !== repeat.value) {
      problem('The two passwords must match.');
      return false;
    }
    return true;
  }
  encrypted.onchange = () => {
    forget();
    outputs();
  };
  const draft = markup({ el, btn, block, text });
  const margin = el('input', { type: 'number', min: 0, max: 40, value: 0 });
  const mark = el('input', { maxLength: 80, placeholder: 'Optional text' });
  const numbers = el('input', { type: 'checkbox' });
  const extras = el(
    'details',
    {},
    text('summary', 'Crop, watermark & page numbers'),
    block(
      'stack',
      el('label', {}, 'Crop each edge (%)', margin),
      el('label', {}, 'Watermark', mark),
      el('label', { className: 'row net-toggle' }, numbers, 'Add page numbers'),
      text('small', 'Crop hides margins. It does not remove sensitive content.'),
    ),
  );
  const raster = () => ['jpg', 'compact', 'compare'].includes(format.value);
  const profile = el(
    'select',
    { ariaLabel: 'Compression quality' },
    ...Object.entries({
      compact: 'Balanced · 1300 px',
      small: 'Small · 950 px',
      clear: 'Clear text · 1800 px',
    }).map(([value, label]) => el('option', { value }, label)),
  );
  const warning = text('small', '');
  const limits = text('small', '');
  function refreshOptions() {
    title.placeholder = protecting()
      ? 'Protected copy'
      : format.value === 'redact'
        ? 'Redacted copy'
        : repairing()
          ? 'Repaired copy'
          : 'Combined';
    limits.textContent =
      format.value === 'redact'
        ? 'Up to 64 MB. Keep your original PDF.'
        : 'Up to 64 MB and 500 pages, or 50 separate pages. Forms and signatures may lose functionality.';
    credentials.hidden = mode === 'pdf' ? !protecting() : !encrypted.checked;
    extras.hidden = !api.beginAsset || raster() || fixed();
    if (mode === 'pdf') draft.show(checked(), format.value);
    for (const range of root.querySelectorAll('.doc-options input')) range.disabled = fixed();
    profile.hidden = format.value !== 'compact';
    warning.hidden = !raster() && !fixed();
    warning.textContent =
      format.value === 'compact'
        ? 'Creates an image-only PDF. Searchable text, links and forms are lost. File size can increase.'
        : 'Saves the selected pages as JPEG images in a ZIP.';
    if (repairing())
      warning.textContent =
        'Choose one unprotected PDF. Rebuild all readable pages in their original order. Forms, links and signatures may be lost. Check every page before relying on the copy.';
    if (format.value === 'compare')
      warning.textContent =
        'Select two PDFs with the same number of pages or matching ranges, up to 20 pairs. Changed pixels appear in red over a faded copy of the second page. Small shifts may highlight whole lines. This does not compare text.';
    if (editing())
      warning.textContent = 'This exports the entire file. Ranges and rotation are ignored.';
    if (protecting())
      warning.textContent =
        'Choose one unencrypted PDF. A password will be required to open the entire copy. Keep the original.';
    if (format.value === 'redact')
      warning.textContent =
        'Load each page you need to mark. The entire PDF becomes images with the marked pixels removed. Text search, forms and links are lost. Review all pages before sharing. Maximum 50 pages.';
    for (const angle of root.querySelectorAll('.doc-options select'))
      angle.disabled = raster() || fixed();
  }
  root.addEventListener('input', () => {
    if (error) prompt.textContent = error = '';
  });
  format.onchange = () => {
    forget();
    refreshOptions();
  };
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
    const previous = state;
    state = JSON.parse(now);
    if (state.share && !previous.share) draft.reset();
    const incoming = new Map(state.items.map((x) => [x.id, x]));
    items = items.filter((x) => incoming.has(x.id));
    for (const item of items) item.duplicateGroup = incoming.get(item.id).duplicateGroup;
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
      item.duplicateGroup ? 'Duplicate group ' + item.duplicateGroup : '',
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
    forget();
    const selection = checked();
    const count = selection.length;
    const size = selection.reduce((total, x) => total + Math.max(0, x.size), 0);
    const stats =
      count + ' selected · ' + (selection.some((x) => x.size < 0) ? 'Size unknown' : sizes(size));
    $('stats').textContent = stats;
    actions.replaceChildren();
    if (!count) {
      if (mode === 'pdf') draft.reset();
      return;
    }
    function operate(kind, name) {
      const ids = JSON.stringify(selection.map((x) => x.id));
      if (kind === 'zip' && encrypted.checked && !validSecret()) return;
      const key =
        kind === 'zip' && encrypted.checked ? password.value : kind === 'extract' ? unlock.value : '';
      forget();
      run(() => (key ? api.secureFiles(kind, ids, name, key) : api.files(kind, ids, name)));
      toolbar.scrollIntoView({ block: 'start' });
    }
    const summary = text('strong', stats);
    refreshOptions();
    if (mode === 'pdf') {
      actions.append(
        block(
          'box stack',
          summary,
          el('label', {}, 'Export as', format),
          warning,
          profile,
          credentials,
          draft.panel,
          extras,
          el('label', {}, 'Output name', title),
          limits,
          btn('Create PDF output', () => create(selection, size), 'primary'),
        ),
      );
    } else {
      actions.append(
        block(
          'box stack',
          summary,
          count > 1 ? btn('Check duplicates', () => operate('duplicates', '')) : null,
          count === 1 ? btn('Save As', () => operate('save', '')) : null,
          count === 1 && /\.zip$/i.test(selection[0].name)
            ? block(
                'stack',
                el('label', {}, 'ZIP password (if encrypted)', unlock),
                btn('Extract ZIP to folder', () => operate('extract', '')),
              )
            : null,
          el('label', {}, 'ZIP name', zipTitle),
          el('label', { className: 'row net-toggle' }, encrypted, 'Encrypt ZIP with AES-256'),
          encrypted.checked
            ? text(
                'small',
                'Filenames remain visible. Up to 512 MiB of files. Use an AES-compatible ZIP reader.',
              )
            : null,
          credentials,
          btn(
            encrypted.checked ? 'Create encrypted ZIP' : 'Create ZIP',
            () => operate('zip', zipTitle.value.trim() || 'Files'),
            'primary',
          ),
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
      text('h2', pdf ? 'Work with PDFs' : 'Organize files'),
      text(
        'small',
        pdf
          ? 'Choose PDFs, then select an export below. For page ranges, enter 1, 3-5 or 5-2 for reverse order.'
          : 'Choose files or a folder’s top level. Only checked, visible files are included. Select one ZIP to extract it.',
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
            forget();
            format.value = 'pdf';
            mark.value = '';
            margin.value = 0;
            numbers.checked = false;
            extras.open = false;
            draft.reset();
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
    if (!countOnly && repairing() && selection.length !== 1)
      return problem('Choose exactly one PDF to repair.');
    if (!countOnly && protecting() && selection.length !== 1)
      return problem('Choose exactly one PDF to protect.');
    if (!countOnly && protecting() && !validSecret()) return;
    const split = ['zip', 'jpg'].includes(format.value);
    if (!countOnly && format.value === 'compare' && selection.length !== 2)
      return problem('Choose exactly two PDFs to compare.');
    if (!countOnly && !fixed() && !raster() && (!margin.validity.valid || !margin.value))
      return problem('Enter a crop from 0 to 40 percent.');
    if (!countOnly && !fixed() && !raster() && /[^ -~]/.test(mark.value))
      return problem('Use basic Latin letters, numbers and punctuation for the watermark.');
    const edit = !countOnly && editing() ? draft.data() : null;
    if (!countOnly && editing() && (!edit || selection.length !== 1))
      return problem(
        format.value === 'redact'
          ? 'Select one PDF, load a page and drag over an area to remove.'
          : 'Select a single PDF and load fields or draw first.',
      );
    const settings = {
      edit,
      protect: !countOnly && protecting(),
      password: !countOnly && protecting() ? password.value : undefined,
      repair: repairing(),
      compare: format.value === 'compare',
      raster: raster(),
      profile: profile.value,
      mark: mark.value.trim(),
      numbers: numbers.checked,
      margin: +margin.value,
    };
    forget();
    const fail = (msg) => {
      stopWorker();
      api.cancel();
      error = msg;
      update(true);
    };
    try {
      error = '';
      const name =
        title.value.trim() ||
        (['protect', 'redact', 'repair'].includes(format.value)
          ? selection[0].name.replace(/\.pdf$/i, '') +
            '-' +
            { protect: 'protected', redact: 'redacted', repair: 'repaired' }[format.value]
          : 'Combined');
      if (
        !countOnly &&
        !(format.value === 'jpg' ? api.beginAsset(name, 'jpg', true) : api.begin(name, split))
      )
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
      worker.postMessage({ items: selection, split, countOnly, settings });
    } catch (e) {
      fail('Could not open the PDF tools.');
    }
  }
  setInterval(() => {
    if (state.state !== 'idle') update();
  }, 500);
  return {
    forget,
    select(id) {
      if (worker || (state.state && state.state !== 'idle')) return;
      mode = ['files', 'pack', 'extract'].includes(id) ? 'files' : 'pdf';
      if (mode === 'files') {
        encrypted.checked = id === 'pack';
        query.value = id === 'extract' ? '.zip' : '';
        return;
      }
      if (id === 'documents') return;
      format.value =
        {
          protect: 'protect',
          redact: 'redact',
          repair: 'repair',
          compare: 'compare',
          forms: 'forms',
          sign: 'ink',
          edit: 'ink',
          'pdf-to-jpg': 'jpg',
          compress: 'compact',
          split: 'zip',
        }[id] || 'pdf';
      extras.open = ['crop', 'page-numbers', 'watermark'].includes(id);
      mark.value = '';
      margin.value = 0;
      numbers.checked = id === 'page-numbers';
    },
    render() {
      $('content').append(root);
      if (!worker) update(true);
    },
  };
}
