import { updates } from './updates.js';
import { formats } from './office.js';
import catalog from './catalog.json';

const paths = {
  settings:
    'M4 6h3m4 0h9M4 12h9m4 0h3M4 18h3m4 0h9M11 6a2 2 0 1 1-4 0 2 2 0 0 1 4 0M17 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0M11 18a2 2 0 1 1-4 0 2 2 0 0 1 4 0',
  receipt: 'M5 3l3 2 4-2 4 2 3-2v18l-3-2-4 2-4-2-3 2zM9 9h6m-6 4h4',
  arrow: 'M6 18 18 6M7 6h11v11',
  library: 'M3 4v16M8 4v16M13 5l4-1 4 15-4 1z',
  lists: 'M3 5h12M3 10h12M3 15h7M15 17a3 3 0 1 0 0 .1V7l6-2v4l-6 2',
  studio: 'M4 4h16v16H4zM4 9h16M8 4l3 5m3-5 3 5M10 12l5 3-5 3z',
  internet: 'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  documents: 'M5 3h9l5 5v13H5zM14 3v6h5M9 13h6m-6 4h4',
  photos: 'M3 4h18v16H3zM4 17l6-6 5 5 3-3 3 3M16 8a1 1 0 1 0 0 .1',
  transfers: 'M3 8h17l-5-5M21 16H4l5 5',
  laptop: 'M4 5h16v12H4zM2 20h20',
  files: 'M2 6h8l2 2h10v12H2z',
  star: 'M12 3l2.9 5.7 6.3 1-4.6 4.5 1.1 6.3-5.7-3-5.7 3 1.1-6.3-4.6-4.5 6.3-1z',
  scans: 'M8 4H4v4m12-4h4v4M4 16v4h4m12-4v4h-4M8 9h8m-8 3h8m-8 3h5',
  office: 'M5 3h10l4 4v14H5zM14 3v5h5M9 12h6m-6 4h6',
  home: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  search: 'M17 10a7 7 0 1 0 0 .1M15.5 15.5 21 21',
  qr: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h3v3h4v4h-4m-3 0v-1',
};
function icon(key) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg'),
    path = document.createElementNS(ns, 'path');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  path.setAttribute('d', paths[key] || paths.home);
  svg.append(path);
  return svg;
}
const extras = [
  ['local-resize', 'Resize photos', 'Photos', 'Fit photos within a bounding box.'],
  ['local-convert', 'Convert photos', 'Photos', 'Export JPEG, PNG or WebP.'],
  ['local-clean', 'Remove photo metadata', 'Photos', 'Re-encode photos without EXIF or GPS.'],
  ['local-scan', 'Scan to PDF', 'Photos', 'Combine pictures into a PDF.'],
  ['local-qr', 'Create QR code', 'Utilities', 'Encode a web address or Wi-Fi details.'],
  ['workflow', 'Create a Workflow', 'Workflow', 'Chain several tools into one run.'],
  ['shuttle', 'Clipboard & file shelf', 'Shuttle', 'Send text and files between devices.'],
  ['screen-record', 'Screen recorder', 'Android', 'Use the system recorder from Quick Settings.'],
];
const personal = [
  ['library', 'Library', 'Media', 'Import and play local audio and video.'],
  ['lists', 'Playlists', 'Media', 'Organize offline tracks.'],
  ['studio', 'Media editor', 'Media', 'Trim, compress or mute video and extract M4A audio.'],
  ['documents', 'Files & PDF', 'Files', 'Organize documents and create archives.'],
  ['files', 'File manager', 'Files', 'Copy, number, archive or unpack files.'],
  [
    'photos',
    'Photo tools',
    'Photos',
    'Crop, rotate, mirror, adjust brightness, contrast and saturation.',
  ],
  ['transfers', 'Transfers', 'Laptop', 'Pair and import from download history.'],
  ['legacy', 'Phone tools', 'Utilities', 'Open the classic photo, scan and QR utilities.'],
];
const photoModes = {
  'local-resize': 'resize',
  'local-convert': 'convert',
  'local-clean': 'clean',
  'local-scan': 'scan',
  'local-qr': 'qr',
  'jpg-to-pdf': 'scan',
  'scan-to-pdf': 'scan',
  images: 'resize',
  'photo-size': 'compress',
  scrub: 'clean',
  'file-converter': 'convert',
  photos: 'edit',
  cutout: 'cutout',
};
const pdfModes = [
  'protect',
  'redact',
  'repair',
  'compare',
  'forms',
  'sign',
  'edit',
  'merge',
  'split',
  'organize',
  'rotate',
  'crop',
  'watermark',
  'page-numbers',
  'pdf-to-jpg',
  'compress',
];
const descriptions = {
  cutout: 'Tap a plain background to remove it and export a transparent PNG.',
  ocr: 'Read printed English in PDFs or images. Save searchable PDFs or corrected text.',
  receipt: 'Read a receipt offline, check suggested fields and export CSV.',
  ...Object.fromEntries(Object.entries(formats).map(([id, entry]) => [id, entry[2]])),
  compare: 'Highlight visual changes between two PDFs, up to 20 page pairs.',
  forms: 'Fill common text, check and choice fields. Optionally flatten them.',
  sign: 'Draw a visual signature on one PDF page.',
  edit: 'Draw or highlight on one PDF page.',
  animation: 'Make a looping GIF or animated WebP from up to 15 seconds of video.',
  normalize: 'Level a clip to a target of −16 LUFS and save stereo WAV.',
  repair: 'Rebuild a damaged PDF index and page tree into a separate copy.',
  trim: 'Re-encode a selected time range to MP4 or M4A.',
  download: 'Public HTTPS files, posts and supported playlists.',
  scrub: 'Remove metadata from photos by re-encoding.',
  'scan-to-pdf': 'Combine selected photos into a PDF.',
  'file-converter': 'Convert photos to JPEG, WebP or PNG. Use Media editor for MP4 or M4A.',
  organize: 'Reorder or extract pages with ranges.',
  watermark: 'Add a text watermark to the selected pages.',
  crop: 'Trim equal margins from each edge.',
  compress: 'Flatten pages to smaller JPEG images. Text will no longer be searchable.',
  extract: 'Extract a standard or AES-encrypted ZIP to a folder you choose.',
  pack: 'Create a password-protected AES-256 ZIP. Filenames stay visible.',
  protect: 'Require a password to open a new AES-256 PDF copy.',
  redact: 'Drag over private details and export a permanently masked image-only PDF.',
};
export function dashboard({
  $,
  el,
  block,
  btn,
  text,
  go,
  native,
  openLaptop,
  files,
  studio,
  photos,
  converter,
  scanner,
  applyTheme,
  librarySearch,
  reader,
  openCaptions,
  direct,
  modal,
}) {
  const home = block('stack hub-home'),
    search = el('input', { type: 'search', placeholder: 'Search all tools', autocomplete: 'off' });
  const filters = block('row hub-filters'),
    cards = block('hub-cards'),
    list = block('stack hub-list');
  const heading = block('row hub-heading');
  const tools = [...personal, ...extras, ...catalog];
  const pins = new Set(JSON.parse(localStorage.getItem('hub-pins') || '[]'));
  let filter = ['All', 'Offline', 'Pinned'].includes(localStorage.getItem('hub-start'))
      ? localStorage.getItem('hub-start')
      : 'All',
    scroll = 0;
  const route = (id) =>
    id === 'subtitles'
      ? 'library'
      : scanner && ['ocr', 'receipt'].includes(id)
        ? 'scans'
        : converter && formats[id]
          ? 'office'
          : photoModes[id]
            ? 'photos'
            : pdfModes.includes(id)
              ? 'documents'
              : ['trim', 'video-compress', 'animation', 'normalize'].includes(id)
                ? 'studio'
                : id === 'download'
                  ? 'internet'
                  : ['extract', 'pack'].includes(id)
                    ? 'files'
                    : personal.some((x) => x[0] === id)
                      ? id
                      : null;
  const fast = [
    ['library', 'Library', 'Audio & video'],
    ['download', 'Downloads', 'Public links'],
    ['studio', 'Media editor', 'Trim & compress'],
    ['documents', 'Files & PDF', 'Pages & ZIPs'],
    ['photos', 'Photo tools', 'Edit & convert'],
    ['local-qr', 'QR code', 'Web & Wi-Fi'],
  ];
  const brand = btn('', () => go('home'), 'brand');
  brand.append(
    el('img', { src: 'icon.png', width: 34, height: 34, alt: '' }),
    text('strong', 'GPT Hub'),
  );
  const back = btn('All tools', () => go('home'), 'hub-back');
  back.prepend(icon('home'));
  const pair = btn('', () => go('transfers'), 'hub-pair');
  const nav = document.querySelector('nav');
  nav.hidden = true;
  const settings = btn('', showSettings, 'hub-settings-button');
  settings.setAttribute('aria-label', 'Settings');
  settings.append(icon('settings'));
  document.querySelector('header').replaceChildren(brand, back, pair, settings, nav);
  document.body.classList.add('has-hub');
  function launch(id, remote = false) {
    scroll = window.scrollY;
    const dest = route(id);
    if (id === 'screen-record')
      return modal(
        text('h2', 'Screen recorder'),
        text(
          'p',
          'Swipe down twice and tap Screen record in Android Quick Settings. If it is missing, edit your tiles to add it. You can trim the saved recording in Media editor.',
        ),
        btn('Open media editor', () => {
          document.querySelector('dialog').close();
          go('studio');
        }),
      );
    if (!remote && id === 'subtitles') return openCaptions();
    if (remote || !dest) return openLaptop(id);
    if (id === 'legacy') return native.phoneTools();
    if (dest === 'scans' && scanner.select(id) === false) return;
    if (dest === 'office') converter.select(id);
    if (dest === 'photos') photos.select(photoModes[id]);
    if (dest === 'documents' || dest === 'files') files.select(id);
    if (dest === 'studio') studio.select(id);
    go(dest === 'files' ? 'documents' : dest);
  }
  function symbol(id) {
    const dest = id === 'local-qr' ? 'qr' : route(id) || 'laptop';
    return block(
      'hub-icon ' + (id === 'receipt' ? 'receipt' : dest),
      icon(id === 'receipt' ? id : dest),
    );
  }
  if (scanner)
    fast.push(['ocr', 'Scan & read', 'Searchable PDFs'], ['receipt', 'Receipts', 'Review & save CSV']);
  const shortcuts = new Map();
  for (const [id, label, caption] of fast) {
    const button = btn('', () => launch(id), 'hub-fast');
    button.append(
      block('row hub-tile-top', symbol(id), icon('arrow')),
      block('grow', text('strong', label), text('small', caption)),
    );
    shortcuts.set(id, { label, button });
    cards.append(button);
  }
  if (converter) {
    const shortcut = btn('', () => go('office'), 'hub-fast hub-office');
    shortcut.append(
      symbol('pdf-to-word'),
      block('grow', text('strong', 'Document converter'), text('small', 'PDF, Office, Markdown & HTML')),
    );
    shortcuts.set('office', { label: 'Document converter', button: shortcut });
    cards.append(shortcut);
  }
  const category = el(
    'select',
    {},
    el('option', { value: '' }, 'All categories'),
    ...[...new Set(tools.map((x) => x[2]))].sort().map((x) => el('option', { value: x }, x)),
  );
  category.setAttribute('aria-label', 'Category');
  const results = block('stack');
  const dock = block('row quick-dock');
  document.body.append(dock);
  function refreshDock() {
    const choice = localStorage.getItem('hub-dock') || 'off';
    dock.hidden = choice === 'off';
    dock.replaceChildren(
      ...[
        ['home', 'Home'],
        ['internet', 'Download'],
        ['library', 'Music'],
        choice === 'files' ? ['documents', 'Files'] : ['lists', 'Lists'],
      ].map(([tab, label]) => btn(label, () => go(tab))),
    );
  }
  refreshDock();
  function preference(name, key, choices) {
    const control = el(
      'select',
      { ariaLabel: name },
      ...Object.entries(choices).map(([value, label]) => el('option', { value }, label)),
    );
    control.value = localStorage.getItem(key) || Object.keys(choices)[0];
    control.onchange = () => {
      localStorage.setItem(key, control.value);
      applyTheme();
      refreshDock();
      if (key === 'hub-start') {
        filter = control.value;
        paint();
      }
    };
    return el('label', { className: 'row' }, name, control);
  }
  function paint() {
    $('stats').textContent = tools.length + ' tools · ' + pins.size + ' pinned';
    const query = search.value.trim().toLowerCase();
    results.replaceChildren(...(query ? librarySearch(query) : []));
    if (query && /manga|books?|cbr|cbz|epub|reader/.test(query))
      results.prepend(btn('Manga & books', reader));
    results.hidden = !results.childElementCount;
    const remote = filter === 'Laptop';
    quick.hidden = !!query || filter !== 'All' || !!category.value;
    for (const b of filters.children) b.setAttribute('aria-pressed', String(b.textContent === filter));
    const shown = tools.filter(([id, name, group, desc]) => {
      if (category.value && category.value !== group) return false;
      if (filter === 'Pinned' && !pins.has(id)) return false;
      if (filter === 'Offline' && (!route(id) || ['download', 'transfers'].includes(id))) return false;
      if (remote && !catalog.some((x) => x[0] === id) && !['workflow', 'shuttle'].includes(id))
        return false;
      const keywords = formats[id] ? ['document converter', 'office', ...formats[id].slice(0, 2)] : [];
      return [name, group, desc, descriptions[id], ...keywords].join(' ').toLowerCase().includes(query);
    });
    if (!query && filter === 'All') shown.sort(([a], [b]) => Number(pins.has(b)) - Number(pins.has(a)));
    heading.replaceChildren(
      text('h2', (query ? 'Results' : filter === 'All' ? 'All tools' : filter) + ' · ' + shown.length),
      category,
    );
    list.replaceChildren();
    for (const [id, name, group, desc] of shown) {
      const paired = remote || !route(id);
      const tag =
        id === 'screen-record'
          ? 'Android'
          : id === 'transfers'
            ? 'Wi-Fi'
            : paired
              ? 'Laptop'
              : id === 'download'
                ? 'Internet'
                : 'Offline';
      const action = btn('', () => launch(id, remote), 'hub-action');
      action.append(
        symbol(paired ? 'laptop' : id),
        block(
          'grow',
          text('strong', name),
          text('small', paired ? desc : descriptions[id] || desc),
          text('span', tag + ' · ' + group),
        ),
      );
      const star = btn(
        '',
        () => {
          if (pins.has(id)) pins.delete(id);
          else pins.add(id);
          localStorage.setItem('hub-pins', JSON.stringify([...pins]));
          paint();
        },
        'hub-star',
      );
      star.append(icon('star'));
      star.setAttribute('aria-label', (pins.has(id) ? 'Unpin ' : 'Pin ') + name);
      star.setAttribute('aria-pressed', String(pins.has(id)));
      const row = block('hub-item', action, star);
      row.dataset.tool = id;
      list.append(row);
    }
    if (!shown.length)
      list.append(
        text(
          'p',
          filter === 'Pinned'
            ? 'Tap a star to pin a tool.'
            : 'No tools match. Try a different category or search.',
        ),
      );
  }
  for (const name of ['All', 'Offline', 'Laptop', 'Pinned'])
    filters.append(
      btn(name, () => {
        filter = name;
        category.value = '';
        paint();
      }),
    );
  search.oninput = category.onchange = paint;
  const defaults = [...shortcuts.keys()];
  let order = (localStorage.getItem('hub-shortcuts') || '').split(',').filter((id) => shortcuts.has(id));
  if (!order.length) order = defaults.slice();
  function renderQuick() {
    cards.replaceChildren(...order.map((id) => shortcuts.get(id).button));
  }
  renderQuick();
  function customize() {
    const dialog = document.querySelector('dialog');
    const rows = block('stack');
    function save() {
      localStorage.setItem('hub-shortcuts', order.join(','));
      renderQuick();
      paintRows();
    }
    function paintRows() {
      rows.replaceChildren(
        ...[...order, ...defaults.filter((id) => !order.includes(id))].map((id) => {
          const i = order.indexOf(id);
          const toggle = el('input', {
            type: 'checkbox',
            checked: i >= 0,
            disabled: i >= 0 && order.length === 1,
          });
          toggle.onchange = () => {
            order = i >= 0 ? order.filter((x) => x !== id) : order.concat(id);
            save();
          };
          return block(
            'row',
            el('label', { className: 'grow' }, toggle, shortcuts.get(id).label),
            i > 0
              ? btn('Move up', () => {
                  order.splice(i, 1);
                  order.splice(i - 1, 0, id);
                  save();
                })
              : null,
          );
        }),
      );
    }
    paintRows();
    modal(
      text('h2', 'Customize shortcuts'),
      rows,
      block(
        'row',
        btn('Restore defaults', () => {
          order = defaults.slice();
          save();
        }),
        btn('Done', () => dialog.close(), 'primary'),
      ),
    );
  }
  const quick = block(
    'stack hub-shortcuts',
    block('row', text('h2', 'Quick access'), btn('Customize', customize)),
    block(
      'hub-feature',
      btn('Manga & books', reader, 'books-action'),
      btn('Local subtitles', openCaptions, 'captions-action'),
    ),
    cards,
  );
  const updater = updates({ el, text, block, btn, settings });
  const palette = ['Mint', 'Sky', 'Lilac', 'Peach'];
  const colors = block('hub-colors');
  const compact = el('input', {
    type: 'checkbox',
    checked: localStorage.getItem('hub-compact') === 'on',
  });
  function applyAppearance(accent) {
    document.documentElement.dataset.accent = accent;
    document.body.classList.toggle('hub-compact', compact.checked);
    for (const button of colors.children)
      button.setAttribute('aria-pressed', String(button.textContent === accent));
  }
  for (const name of palette) {
    const chip = btn(name, () => {
      localStorage.setItem('hub-accent', name);
      applyAppearance(name);
    });
    chip.dataset.accent = name;
    colors.append(chip);
  }
  compact.onchange = () => {
    localStorage.setItem('hub-compact', compact.checked ? 'on' : 'off');
    applyAppearance(document.documentElement.dataset.accent);
  };
  const saved = localStorage.getItem('hub-accent');
  applyAppearance(palette.includes(saved) ? saved : palette[0]);
  function showSettings() {
    const dialog = document.querySelector('dialog');
    const appearance = block(
      'stack hub-preferences',
      text('h3', 'Appearance'),
      preference('Theme', 'hub-theme', { dark: 'Dark', light: 'Light', black: 'AMOLED black' }),
      preference('Home', 'hub-start', { All: 'All tools', Pinned: 'Pinned', Offline: 'Offline' }),
      preference('Bottom navigation', 'hub-dock', {
        off: 'Hidden',
        files: 'Home · Download · Music · Files',
        lists: 'Home · Download · Music · Lists',
      }),
      text('small', 'Accent color'),
      colors,
      el('label', { className: 'row net-toggle' }, compact, 'Compact toolbox'),
    );
    const panel = block(
      'stack hub-settings',
      block(
        'row',
        text('h2', 'Settings'),
        btn(
          'Done',
          () => {
            dialog.close();
            panel.remove();
          },
          'primary',
        ),
      ),
      appearance,
      direct?.settings(),
      updater,
      text('small', 'Changes are saved on this phone.'),
    );
    modal(panel);
    dialog.setAttribute('aria-label', 'Settings');
    dialog.scrollTop = 0;
    dialog.addEventListener(
      'close',
      () => {
        dialog.removeAttribute('aria-label');
        panel.remove();
      },
      { once: true },
    );
  }
  home.append(block('hub-search', icon('search'), search), results, filters, quick, heading, list);
  return {
    header(view) {
      back.hidden = view === 'home';
      pair.hidden = !back.hidden;
      pair.textContent = native.paired() ? 'Paired' : 'Pair laptop';
      pair.prepend(icon('laptop'));
      document.body.classList.toggle('at-home', back.hidden);
    },
    render() {
      $('content').append(home);
      paint();
    },
    restore() {
      window.scrollTo(0, scroll);
    },
    clear() {
      if (!search.value && !category.value && filter === 'All') return false;
      search.value = category.value = '';
      filter = 'All';
      paint();
      window.scrollTo(0, 0);
      return true;
    },
  };
}
