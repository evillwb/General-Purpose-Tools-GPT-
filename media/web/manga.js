// Local-only CBZ shelf. Store the archive once, and decode just the requested page.
import { BlobReader, ZipReader } from '@zip.js/zip.js/lib/zip-core-native.js';
import { sha256 } from '@noble/hashes/sha256';
import { readingCopy, series, bubble } from './reading.js';
const MB = 1048576;
function requireBook(ok) {
  if (!ok) throw Error('Choose a valid CBZ with 1–500 JPG, PNG, WebP or GIF pages (512 MiB maximum).');
}
class Reader extends BlobReader {
  readUint8Array(offset, length) {
    requireBook(length <= 2 * MB);
    return super.readUint8Array(offset, length);
  }
}
export async function openBook(file) {
  requireBook(file.size > 0 && file.size <= 512 * MB);
  const zip = new ZipReader(new Reader(file), {
    useWebWorkers: false,
    strictness: 'strict',
    filenameValidation: 'strict',
    checkCrc32: true,
    checkOverlappingEntry: true,
  });
  try {
    const entries = [],
      names = new Set();
    let total = 0;
    for await (const e of zip.getEntriesGenerator()) {
      requireBook(
        !names.has(e.filename) &&
          names.size < 1000 &&
          !e.encrypted &&
          !/(^\/|\\|:|[\x00-\x1f]|(?:^|\/)\.\.(?:\/|$))/.test(e.filename),
      );
      names.add(e.filename);
      if (
        e.directory ||
        !/\.(?:jpe?g|png|webp|gif)$/i.test(e.filename) ||
        e.filename.startsWith('__MACOSX/')
      )
        continue;
      total += e.uncompressedSize;
      requireBook(
        entries.length < 500 &&
          total <= 512 * MB &&
          e.uncompressedSize > 0 &&
          e.uncompressedSize <= 24 * MB &&
          [0, 8].includes(e.compressionMethod),
      );
      entries.push(e);
    }
    requireBook(entries.length);
    const sort = new Intl.Collator('en', { numeric: true });
    entries.sort((a, b) => sort.compare(a.filename, b.filename));
    async function page(index) {
      const e = entries[index],
        parts = [];
      let n = 0;
      requireBook(e);
      await e.getData(
        new WritableStream({
          write(data) {
            n += data.length;
            requireBook(n <= e.uncompressedSize);
            parts.push(new Blob([data]));
          },
        }),
      );
      requireBook(n === e.uncompressedSize);
      const blob = new Blob(parts);
      const head = new Uint8Array(await blob.slice(0, 12).arrayBuffer());
      const magic = String.fromCharCode(...head);
      const type = magic.startsWith('\xff\xd8\xff')
        ? 'jpeg'
        : magic.startsWith('\x89PNG\r\n\x1a\n')
          ? 'png'
          : /^GIF8[79]a/.test(magic)
            ? 'gif'
            : /^RIFF[\s\S]{4}WEBP/.test(magic)
              ? 'webp'
              : null;
      requireBook(type);
      return blob.slice(0, blob.size, 'image/' + type);
    }
    return { page, count: entries.length, close: () => zip.close() };
  } catch (error) {
    await zip.close();
    throw error;
  }
}
let opening;
function database() {
  if (!opening)
    opening = new Promise((resolve, reject) => {
      const req = indexedDB.open('hub-manga', 1);
      req.onupgradeneeded = () => {
        for (const store of ['books', 'files']) req.result.createObjectStore(store);
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  return opening;
}
async function access(op, write = false) {
  const db = await database();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(['books', 'files'], write ? 'readwrite' : 'readonly');
    tx.onabort = () => reject(tx.error || Error('Cannot save. Check device storage.'));
    const req = op(tx.objectStore('books'), tx.objectStore('files'));
    tx.oncomplete = () => resolve(req?.result);
  });
}
function update(book) {
  return access((b) => b.put(book, book.id), true);
}
async function imageFor(blob) {
  const url = URL.createObjectURL(blob),
    img = new Image();
  try {
    img.src = url;
    await img.decode();
    requireBook(img.naturalWidth * img.naturalHeight <= 48000000);
    return img;
  } catch (e) {
    URL.revokeObjectURL(url);
    throw Error('Page cannot be displayed. Check its size and image format.');
  }
}
export async function addBook(file, name, progress = () => {}) {
  requireBook(file.size > 0 && file.size <= 512 * MB);
  const hash = sha256.create();
  for (let i = 0; i < file.size; i += 2 * MB)
    hash.update(new Uint8Array(await file.slice(i, i + 2 * MB).arrayBuffer()));
  const id = Array.from(hash.digest(), (b) => b.toString(16).padStart(2, '0')).join('');
  const existing = await access((b) => b.get(id));
  if (existing) return existing;
  file = await readingCopy(file, name, progress);
  const zip = await openBook(file);
  try {
    const img = await imageFor(await zip.page(0)),
      canvas = document.createElement('canvas');
    canvas.width = 156;
    canvas.height = Math.max(1, Math.min(260, Math.round((156 * img.naturalHeight) / img.naturalWidth)));
    try {
      canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
    } finally {
      URL.revokeObjectURL(img.src);
    }
    const book = {
      id,
      name: name.replace(/\.(cbz|cbr|pdf|epub)$/i, '').slice(0, 180) || 'Chapter',
      cover: canvas.toDataURL('image/jpeg', 0.76),
      count: zip.count,
      page: 0,
      marks: [],
      favorite: false,
      added: Date.now(),
      read: 0,
    };
    await access((books, files) => {
      books.add(book, id);
      files.add(file, id);
    }, true);
    return book;
  } finally {
    await zip.close();
  }
}

export function manga({ btn, el, block, text, subscriptions }) {
  const panel = el('dialog', { className: 'manga-panel', ariaLabel: 'Manga library' });
  let dispose = () => {},
    generation = 0;
  function reset() {
    generation++;
    dispose();
    dispose = () => {};
    panel.onkeydown = null;
    panel.replaceChildren();
    return generation;
  }
  panel.onclose = () => {
    if (!panel.open) {
      reset();
      panel.remove();
    }
  };
  function close() {
    panel.close();
  }
  async function shelf() {
    if (!panel.open) {
      document.body.append(panel);
      panel.showModal();
    }
    const token = reset();
    const books = await access((b) => b.getAll());
    if (token !== generation) return;
    const grid = block('manga-grid'),
      status = text(
        'small',
        'Stored on this device. CBZ · CBR · PDF · EPUB. Reading copies up to 500 pages. Non-CBZ files up to 128 MB.',
      );
    const search = el('input', { placeholder: 'Search chapters', type: 'search', oninput: draw });
    const filter = el(
      'select',
      { onchange: draw },
      ...['All chapters', 'Continue reading', 'Favorites', 'Bookmarks', 'Recently read'].map((x) =>
        text('option', x),
      ),
    );
    const picker = el('input', {
      type: 'file',
      multiple: true,
      accept: '.cbz,.cbr,.pdf,.epub,application/vnd.comicbook+zip,application/zip',
      hidden: true,
    });
    const add = btn('Import books', () => picker.click(), 'primary');
    picker.onchange = async () => {
      add.disabled = true;
      const errors = [];
      for (const file of picker.files) {
        if (token !== generation) break;
        status.textContent = 'Checking ' + file.name;
        try {
          const b = await addBook(file, file.name, (msg) => (status.textContent = msg));
          if (!books.some((item) => item.id === b.id)) books.push(b);
        } catch (e) {
          errors.push(file.name + ' · ' + e.message);
        }
      }
      status.textContent = errors.join(' / ') || 'Saved offline. Duplicate chapters are skipped.';
      add.disabled = false;
      picker.value = '';
      draw();
    };
    const group = el('select', { ariaLabel: 'Series and volume', onchange: draw });
    function draw() {
      const selected = group.value;
      const grouped = new Map();
      for (const book of books) {
        const info = series(book.name);
        const title = book.series || info.series;
        const label = title + (info.volume ? ' · Vol. ' + info.volume : '');
        if (label) grouped.set(label, (grouped.get(label) || 0) + 1);
      }
      group.replaceChildren(
        el('option', { value: '' }, 'All series'),
        ...Array.from(grouped)
          .sort()
          .map(([name, count]) => el('option', { value: name }, name + ' (' + count + ')')),
      );
      if (grouped.has(selected)) group.value = selected;
      const mode = filter.selectedIndex;
      const matches = books.filter(
        (b) =>
          (!group.value ||
            group.value ===
              (b.series || series(b.name).series) +
                (series(b.name).volume ? ' · Vol. ' + series(b.name).volume : '')) &&
          b.name.toLowerCase().includes(search.value.trim().toLowerCase()) &&
          [true, b.read && b.page + 1 < b.count, b.favorite, b.marks.length, b.read][mode],
      );
      matches.sort((a, b) =>
        group.value
          ? series(a.name).chapter - series(b.name).chapter
          : mode === 0
            ? b.added - a.added
            : b.read - a.read,
      );
      grid.replaceChildren(
        ...matches.map((b) => {
          const cover = el('img', { src: b.cover, alt: '', loading: 'lazy' });
          const read = btn('', () => reader(b), 'manga-cover');
          read.append(
            cover,
            text('strong', b.name),
            text(
              'small',
              (b.read ? 'Page ' + (b.page + 1) + ' / ' + b.count : b.count + ' pages') +
                (b.marks.length ? ' · ' + b.marks.length + ' marked' : ''),
            ),
          );
          return block(
            'box stack',
            read,
            block(
              'row',
              btn(b.favorite ? '♥' : '♡', async () => {
                b.favorite = !b.favorite;
                await update(b);
                draw();
              }),
              btn('Series', async () => {
                const value = prompt(
                  'Series name · leave empty for automatic grouping',
                  b.series || series(b.name).series,
                );
                if (value !== null) {
                  b.series = value.trim().slice(0, 100);
                  await update(b);
                  draw();
                }
              }),
              btn('Rename', async () => {
                const name = prompt('Chapter title', b.name)?.trim().slice(0, 180);
                if (name) {
                  b.name = name;
                  await update(b);
                  draw();
                }
              }),
              btn('Remove', async () => {
                if (!confirm('Remove ' + b.name + ' and its reading progress from this device?')) return;
                await access((m, f) => {
                  m.delete(b.id);
                  f.delete(b.id);
                }, true);
                books.splice(books.indexOf(b), 1);
                draw();
              }),
            ),
          );
        }),
      );
      if (!matches.length)
        grid.append(
          text('p', books.length ? 'No matching chapters.' : 'Your offline chapters will appear here.'),
        );
    }
    panel.append(
      block('row', text('h2', 'Manga library'), add, picker, btn('Close', close)),
      block('row', search, filter, group),
      status,
      subscriptions(),
      grid,
    );
    draw();
  }
  async function reader(b) {
    const file = await access((_, f) => f.get(b.id));
    if (!file) throw Error('Chapter removed.');
    const zip = await openBook(file);
    if (!panel.open) {
      await zip.close();
      return;
    }
    const token = reset();
    let current = null,
      busy = false;
    let observer,
      scrollGeneration = 0;
    function clearPages() {
      observer?.disconnect();
      scrollGeneration++;
      for (const image of stage.querySelectorAll('img')) URL.revokeObjectURL(image.src);
      stage.replaceChildren();
      current = null;
    }
    dispose = () => {
      clearPages();
      zip.close().catch(() => {});
      panel.classList.remove('manga-reading');
    };
    panel.classList.add('manga-reading');
    const stage = block('manga-page'),
      label = text('strong', ''),
      status = text('small', '');
    const slider = el('input', {
      type: 'range',
      min: 1,
      max: b.count,
      value: b.page + 1,
      ariaLabel: 'Go to page',
      onchange: () => show(+slider.value - 1),
    });
    const layout = el(
      'select',
      { ariaLabel: 'Page layout' },
      ...['Single', 'Vertical', 'Two pages'].map((title) => text('option', title)),
    );
    layout.value = localStorage.getItem('book-layout') || 'Single';
    const rtl = el('input', { type: 'checkbox', checked: localStorage.getItem('book-rtl') === '1' });
    const step = () => (layout.value === 'Two pages' ? 2 : 1);
    const prev = btn('Previous', () => show(Math.max(0, b.page - step()))),
      next = btn('Next', () => show(b.page + step()));
    function advance(right) {
      (right !== rtl.checked ? next : prev).click();
    }
    layout.onchange = rtl.onchange = () => {
      localStorage.setItem('book-layout', layout.value);
      localStorage.setItem('book-rtl', rtl.checked ? '1' : '0');
      stage.focus();
      show(b.page);
    };
    const mark = btn('Bookmark', async () => {
      if (!current || busy) return;
      b.marks = b.marks.includes(b.page)
        ? b.marks.filter((i) => i !== b.page)
        : [...b.marks, b.page].sort((a, b) => a - b);
      await update(b);
      controls();
    });
    const marks = el('select', {
      ariaLabel: 'Bookmarks',
      onchange: () => {
        if (marks.value) show(+marks.value - 1);
      },
    });
    function controls() {
      label.textContent = b.page + 1 + ' / ' + b.count;
      slider.value = b.page + 1;
      prev.disabled = b.page === 0;
      next.disabled = b.page + step() >= b.count;
      if (step() === 2 && b.page + 1 < b.count)
        label.textContent = b.page + 1 + '–' + (b.page + 2) + ' / ' + b.count;
      mark.textContent = b.marks.includes(b.page) ? '★ Marked' : 'Bookmark';
      marks.replaceChildren(
        el('option', { value: '' }, 'Bookmarks (' + b.marks.length + ')'),
        ...b.marks.map((i) => el('option', { value: i + 1 }, 'Page ' + (i + 1))),
      );
    }
    function vertical(i) {
      const strip = scrollGeneration;
      const cells = Array.from({ length: b.count }, (_, j) =>
        el('div', { className: 'book-cell', datasetIndex: j }),
      );
      stage.append(...cells);
      for (const [j, cell] of cells.entries()) cell.dataset.index = j;
      observer = new IntersectionObserver(
        (entries) => {
          for (const { target: cell, isIntersecting } of entries) {
            const j = +cell.dataset.index;
            if (!isIntersecting) {
              if (cell.firstChild) {
                cell.style.aspectRatio =
                  cell.firstChild.naturalWidth + '/' + cell.firstChild.naturalHeight;
                URL.revokeObjectURL(cell.firstChild.src);
              }
              cell.replaceChildren();
              cell.ticket = null;
              continue;
            }
            if (cell.ticket) continue;
            const ticket = (cell.ticket = {});
            zip
              .page(j)
              .then(imageFor)
              .then((img) => {
                if (cell.ticket !== ticket || strip !== scrollGeneration)
                  return URL.revokeObjectURL(img.src);
                img.alt = b.name + ' · page ' + (j + 1);
                cell.style.aspectRatio = img.naturalWidth + '/' + img.naturalHeight;
                cell.replaceChildren(img);
                if (b.page === j) current = img;
              })
              .catch(() => (status.textContent = 'Cannot display page ' + (j + 1)));
          }
        },
        { root: stage, rootMargin: '200px' },
      );
      cells.forEach((cell) => observer.observe(cell));
      stage.scrollTop = cells[i].offsetTop - cells[0].offsetTop;
      stage.onscroll = () => {
        const r = stage.getBoundingClientRect();
        const cell = document
          .elementFromPoint(r.left + r.width / 2, r.top + r.height * 0.33)
          ?.closest('.book-cell');
        if (!cell || strip !== scrollGeneration) return;
        current = cell.firstElementChild;
        const j = +cell.dataset.index;
        if (j !== b.page) {
          b.page = j;
          controls();
          update(b).catch(() => (status.textContent = 'Progress could not be saved.'));
        }
      };
    }
    async function show(i) {
      if (busy || i < 0 || i >= b.count) return;
      busy = true;
      layout.disabled = rtl.disabled = true;
      status.textContent = 'Loading…';
      try {
        clearPages();
        stage.onscroll = null;
        stage.classList.toggle('spread', step() === 2);
        stage.classList.toggle('strip', layout.value === 'Vertical');
        stage.dir = rtl.checked ? 'rtl' : 'ltr';
        if (layout.value === 'Vertical') vertical(i);
        else
          for (let j = i; j < Math.min(b.count, i + step()); j++) {
            const img = await imageFor(await zip.page(j));
            if (generation !== token) {
              URL.revokeObjectURL(img.src);
              return;
            }
            img.alt = b.name + ' · page ' + (j + 1);
            img.onclick = () => {
              current = img;
            };
            current ||= img;
            stage.append(img);
            stage.scrollTop = 0;
          }
        b.page = i;
        b.read = Date.now();
        controls();
        await update(b);
        status.textContent = '';
      } catch (e) {
        status.textContent = e.message;
      } finally {
        busy = false;
        layout.disabled = rtl.disabled = false;
      }
    }
    let start;
    stage.ontouchstart = (e) => {
      start = e.touches.length === 1 ? e.touches[0] : null;
    };
    stage.ontouchend = (e) => {
      if (!start) return;
      const end = e.changedTouches[0],
        x = end.clientX - start.clientX;
      if (Math.abs(x) > 55 && Math.abs(x) > Math.abs(end.clientY - start.clientY) * 1.5) advance(x < 0);
      start = null;
    };
    panel.onkeydown = (e) => {
      if (e.target.matches('input,select')) return;
      if (e.key === 'ArrowRight') advance(true);
      if (e.key === 'ArrowLeft') advance(false);
    };
    panel.append(
      block(
        'row',
        btn('Library', shelf),
        text('strong', b.name),
        layout,
        el('label', { className: 'row' }, rtl, 'RTL'),
        btn('Translate', () => {
          if (current?.isConnected) bubble(current, { el, btn, block, text });
        }),
        btn('Close', close),
      ),
      stage,
      block(
        'row',
        prev,
        label,
        next,
        mark,
        marks,
        btn('Fit / width', () => stage.classList.toggle('full-width')),
        status,
      ),
      slider,
    );
    stage.tabIndex = -1;
    stage.focus();
    controls();
    await show(b.page);
  }
  return {
    badge: subscriptions.badge,
    shelf,
    back: () => {
      if (!panel.open) return false;
      if (panel.classList.contains('manga-reading')) shelf();
      else close();
      return true;
    },
  };
}

// Per-device follows. Only an explicit review hands a chapter to Downloads.
export function follows({ el, btn, block, text, note, integrated, review }) {
  const native = window.HubDownloads;
  if (!integrated && !native?.checkSeries) return () => document.createDocumentFragment();
  const key = 'hub-series-v1';
  let rows = [];
  try {
    const parsed = JSON.parse(localStorage.getItem(key));
    if (Array.isArray(parsed)) rows = parsed.slice(0, 30);
  } catch {}
  let draw = () => {},
    checking = false;
  async function inspect(url) {
    const u = new URL(url);
    if (u.protocol !== 'https:' || u.username || u.password || u.port || url.length > 4096)
      throw Error('Use a public HTTPS series page.');
    if (integrated) {
      const r = await fetch('/api/manga/watched/latest', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url }),
      });
      if (!r.ok) throw Error('Cannot read public chapters.');
      return r.json();
    }
    const token = native.checkSeries(url);
    if (!token) throw Error('Wait for the previous check.');
    for (let i = 0; i < 150; i++) {
      await new Promise((resolve) => setTimeout(resolve, 250));
      const raw = native.seriesResult(token);
      if (raw) {
        const out = JSON.parse(raw);
        if (out.error) throw Error(out.error);
        return out;
      }
    }
    throw Error('Series check timed out.');
  }
  function badge() {
    const fresh = rows.filter((r) => r.fresh).length;
    for (const node of document.querySelectorAll('.manga-button'))
      node.textContent = fresh ? 'Manga · ' + fresh + ' new' : 'Manga library';
  }
  function save() {
    localStorage.setItem(key, JSON.stringify(rows));
    badge();
    draw();
  }
  async function check(auto = false) {
    if (checking) return;
    checking = true;
    try {
      for (const row of rows.slice()) {
        if (auto && Date.now() - row.time < 21600000) continue;
        try {
          const found = await inspect(row.url);
          if (!rows.includes(row)) continue;
          if (row.chapter && +found.chapter > +row.chapter) {
            row.fresh = true;
            note(row.title + ' · Chapter ' + found.chapter + ' is available in Manga.');
          }
          if (!row.chapter || +found.chapter >= +row.chapter) Object.assign(row, found);
          row.error = '';
        } catch (e) {
          row.error = e.message;
        }
        row.time = Date.now();
        save();
      }
    } finally {
      checking = false;
      draw();
    }
  }
  const poll = () => {
    if (!document.hidden && rows.length) check(true).catch(() => {});
  };
  setTimeout(poll, 4000);
  setInterval(poll, 600000);
  document.addEventListener('visibilitychange', poll);
  const controls = () => {
    const title = el('input', { placeholder: 'Series name', maxLength: 80 }),
      url = el('input', { type: 'url', placeholder: 'HTTPS series page', maxLength: 4096 }),
      list = block('stack'),
      status = text('small', '');
    draw = () => {
      list.replaceChildren(
        ...rows.map((row) =>
          block(
            'row',
            text('strong', row.title),
            text(
              'small',
              row.error ||
                (row.chapter ? (row.fresh ? 'New · ' : 'Latest · ') + row.chapter : 'Checking…'),
            ),
            row.link
              ? btn('Review latest', () => {
                  row.fresh = false;
                  save();
                  review(row.link);
                })
              : null,
            btn('Unfollow', () => {
              rows = rows.filter((r) => r !== row);
              save();
            }),
          ),
        ),
      );
      status.textContent = checking
        ? 'Checking public chapters…'
        : rows.length + ' followed · Checks every six hours while open.';
    };
    draw();
    return el(
      'details',
      { open: rows.some((r) => r.fresh) },
      text('summary', 'Chapter alerts'),
      block(
        'stack',
        text('small', 'Follow a public series with numbered chapter links. No automatic downloads.'),
        title,
        url,
        block(
          'row',
          btn('Follow series', async () => {
            if (
              checking ||
              rows.length >= 30 ||
              !title.value.trim() ||
              !url.value.trim() ||
              rows.some((r) => r.url === url.value.trim())
            ) {
              status.textContent = 'Check the name and URL, duplicates or 30-series limit.';
              return;
            }
            rows.push({ title: title.value.trim(), url: url.value.trim(), time: 0 });
            title.value = url.value = '';
            save();
            await check(true);
          }),
          btn('Check now', () => check()),
        ),
        status,
        list,
      ),
    );
  };
  controls.badge = badge;
  return controls;
}
