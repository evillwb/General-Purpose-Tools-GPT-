import { watchTools, validMarks } from './watch.js';
import { parseLyrics } from './lyrics.js';
import { openPlaylistZip } from './playlist-zip.js';
import {
  saveProfile,
  normalize,
  matches,
  exportList,
  exportZip,
  previewImport,
  backup,
} from './library-files.js';
import { scans } from './scans.js';
import { office } from './office.js';
import { dashboard } from './dashboard.js';
import { creative } from './creative.js';
import { documents } from './documents.js';
import { editor } from './editor.js';
import { manga, addBook, follows } from './manga.js';
import { downloader } from './downloads.js';
import { parseBlob } from 'music-metadata';
import { sha256 } from '@noble/hashes/sha256';
import { ID3Writer } from 'browser-id3-writer';

const $ = (id) => document.getElementById(id),
  native = window.HubMedia;
function applyTheme() {
  const theme = localStorage.getItem('hub-theme');
  if (['light', 'black'].includes(theme)) document.documentElement.dataset.theme = theme;
  else delete document.documentElement.dataset.theme;
}
applyTheme();
window.addEventListener('storage', applyTheme);
const integrated = location.pathname === '/media.html';
const report = (message) => {
  if (integrated) parent.postMessage({ action: 'media', message }, location.origin);
  else window.chrome?.webview?.postMessage(message);
};
let media = $('media');
const dialog = document.querySelector('dialog');
const sizes = (n) => (n < 1048576 ? Math.ceil(n / 1024) + ' KB' : (n / 1048576).toFixed(1) + ' MB');
const duration = (n) =>
  n ? Math.floor(n / 60) + ':' + String(Math.floor(n % 60)).padStart(2, '0') : '';
const fail = (error) =>
  note(
    error.name === 'QuotaExceededError'
      ? 'Storage full. Free space and try again.'
      : error.message || String(error),
  );
function note(msg) {
  $('notice').textContent = msg;
}
function el(tag, props, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.flat().filter((x) => x != null && x !== false));
  return node;
}
const block = (cls, ...children) => el('div', { className: cls }, ...children);
const text = (tag, msg) => el(tag, {}, msg);
const btn = (label, fn, cls = '') =>
  el(
    'button',
    {
      className: cls,
      onclick: async (e) => {
        try {
          await fn(e.currentTarget);
        } catch (err) {
          fail(err);
          if (dialog.open) alert(err.message);
        }
      },
    },
    label,
  );
function modal(...items) {
  $('editor').replaceChildren(...items.flat().filter(Boolean));
  if (!dialog.open) dialog.showModal();
}
$('cancel').onclick = () => dialog.close();
const supported = /\.(mp3|mp4|m4a|wav|ogg|opus|webm|flac|mkv|mov|aac|m4v)$/i;
function mediaType(name) {
  const ext = name.split('.').pop().toLowerCase();
  return {
    mp3: 'audio/mpeg',
    wav: 'audio/wav',
    m4a: 'audio/mp4',
    flac: 'audio/flac',
    ogg: 'audio/ogg',
    opus: 'audio/ogg',
    aac: 'audio/aac',
    mp4: 'video/mp4',
    m4v: 'video/mp4',
    webm: 'video/webm',
    mkv: 'video/x-matroska',
    mov: 'video/quicktime',
  }[ext];
}
const videoName = /\.(mp4|webm|mkv|mov|m4v)$/i;
let db,
  songs = [],
  lists = [],
  view = native?.openTool ? 'home' : 'library',
  listId = null,
  search = '',
  sort = 'recent',
  kind = 'all';
const selected = () => lists.find((x) => x.id === listId);
function openDB() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open('gpt-hub-media', 3);
    req.onupgradeneeded = () => {
      for (const name of ['songs', 'bodies', 'lists', 'queue', 'parts', 'lyrics', 'trash'])
        if (!req.result.objectStoreNames.contains(name)) req.result.createObjectStore(name);
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}
function read(store, key) {
  return new Promise((resolve, reject) => {
    const t = db.transaction(store).objectStore(store),
      req = key === undefined ? t.getAll() : t.get(key);
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}
function write(...changes) {
  return new Promise((resolve, reject) => {
    const t = db.transaction([...new Set(changes.map((x) => x[0]))], 'readwrite');
    t.oncomplete = resolve;
    t.onabort = () => reject(t.error || Error('Storage write failed.'));
    try {
      for (const [store, key, value] of changes) {
        const s = t.objectStore(store);
        if (value === undefined) s.delete(key);
        else if (typeof value === 'function') {
          // Read and modify the latest playlist within the same transaction.
          const request = s.get(key);
          request.onsuccess = () => {
            try {
              s.put(value(request.result), key);
            } catch (e) {
              t.abort();
              reject(e);
            }
          };
        } else s.put(value, key);
      }
    } catch (e) {
      t.abort();
      reject(e);
    }
  });
}
const covers = new Map();
function albumKey(s) {
  return s?.artist?.trim() && s.album?.trim()
    ? JSON.stringify([s.artist.trim(), s.album.trim()]).normalize('NFKC').toLowerCase()
    : null;
}
function artFor(s) {
  return s?.art || covers.get(albumKey(s));
}
async function refresh() {
  [songs, lists] = await Promise.all([read('songs'), read('lists')]);
  covers.clear();
  for (const song of songs) if (song.art && albumKey(song)) covers.set(albumKey(song), song.art);
  songIndex = new Map(songs.map((s) => [s.id, s]));
  render();
}
async function fingerprint(file) {
  const hash = sha256.create(),
    copies = [];
  // A file picker can return a temporary Android content URI. Keep independent bytes.
  const snapshot = file instanceof File;
  for (let off = 0; off < file.size; off += 2097152) {
    const bytes = new Uint8Array(await file.slice(off, off + 2097152).arrayBuffer());
    hash.update(bytes);
    if (snapshot) copies.push(new Blob([bytes]));
  }
  const id = Array.from(hash.digest(), (n) => n.toString(16).padStart(2, '0')).join('');
  return { id, body: snapshot ? new Blob(copies, { type: file.type }) : file };
}
function thumb(source, width, height) {
  const canvas = el('canvas', { width: 256, height: 256 });
  const size = Math.min(width, height);
  canvas
    .getContext('2d')
    .drawImage(source, (width - size) / 2, (height - size) / 2, size, size, 0, 0, 256, 256);
  return canvas.toDataURL('image/jpeg', 0.86);
}
async function cover(blob) {
  if (blob.size > 12 * 1024 * 1024) throw Error('Use artwork under 12 MB.');
  const pic = await createImageBitmap(blob);
  try {
    return thumb(pic, pic.width, pic.height);
  } finally {
    pic.close();
  }
}
async function frame(file) {
  const url = URL.createObjectURL(file),
    clip = el('video', { muted: true, playsInline: true, preload: 'metadata' });
  try {
    return await new Promise((resolve) => {
      const timer = setTimeout(() => done(null), 4500);
      const done = (img) => {
        clearTimeout(timer);
        resolve(img);
      };
      clip.onerror = () => done(null);
      clip.onloadedmetadata = () => {
        clip.currentTime = Math.min(1, clip.duration / 3 || 0);
      };
      clip.onseeked = () => {
        try {
          done(thumb(clip, clip.videoWidth, clip.videoHeight));
        } catch {
          done(null);
        }
      };
      clip.src = url;
    });
  } finally {
    clip.removeAttribute('src');
    clip.load();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
  }
}
async function describe(file, name) {
  let title = name.replace(/\.[^.]+$/, ''),
    artist = '',
    album = '',
    art = null,
    seconds = 0,
    number = 0;
  const video = videoName.test(name) || file.type.startsWith('video/');
  const parts = title.split(/\s+[-–—]\s+/);
  if (parts.length > 1) {
    artist = parts.shift();
    title = parts.join(' - ');
  }
  try {
    const info = await parseBlob(new File([file], name, { type: file.type }), { skipPostHeaders: true });
    const c = info.common;
    title = c.title || title;
    artist = c.artist || artist;
    album = c.album || '';
    number = c.track?.no || 0;
    seconds = info.format.duration || 0;
    const pic = c.picture?.[0];
    if (pic) art = await cover(new Blob([pic.data], { type: pic.format }));
  } catch {}
  if (video && !art) art = await frame(file);
  return { title, artist, album, number, seconds, art, video };
}
async function importFile(file, name, toList, origin = null, expected = null) {
  if (!file.size || !supported.test(name)) throw Error('Choose a supported audio or video file.');
  const { id, body } = await fingerprint(file),
    existing = await read('songs', id);
  if (expected && expected !== id)
    throw Error('The file changed. Discard this transfer and reload history.');
  file = body;
  if (!file.type || file.type === 'application/octet-stream')
    file = file.slice(0, file.size, mediaType(name));
  const changes = [];
  if (!existing) {
    const song = {
      id,
      name,
      origins: origin ? [origin] : [],
      size: file.size,
      added: Date.now(),
      ...(await describe(file, name)),
    };
    changes.push(
      ['trash', id],
      ['songs', id, song],
      ['bodies', id, file.slice(0, file.size, file.type)],
    );
  }
  if (existing && origin && !existing.origins.includes(origin))
    changes.push(['songs', id, { ...existing, origins: existing.origins.concat(origin) }]);
  if (toList) {
    const list = await read('lists', toList);
    if (list && !list.ids.includes(id))
      changes.push(['lists', toList, { ...list, ids: [...list.ids, id] }]);
  }
  if (changes.length) await write(...changes);
  return !existing;
}
let importing = false;
async function addFiles(files) {
  if (importing || !files.length) return;
  const dest = listId;
  importing = true;
  $('add').disabled = true;
  let added = 0,
    dupes = 0,
    errors = [];
  try {
    for (const [i, f] of files.entries()) {
      note('Importing ' + (i + 1) + ' of ' + files.length + ' · ' + f.name);
      try {
        if (await importFile(f, f.name, dest)) added++;
        else dupes++;
      } catch (err) {
        errors.push(f.name + ' · ' + err.message);
      }
    }
    note(
      added +
        ' added · ' +
        dupes +
        ' identical files skipped' +
        (errors.length ? ' · ' + errors.length + ' failed. ' + errors[0] : ''),
    );
    await refresh();
  } finally {
    importing = false;
    $('add').disabled = false;
  }
}
$('files').onchange = async (e) => {
  const files = Array.from(e.target.files);
  e.target.value = '';
  await addFiles(files);
};
$('add').onclick = () => $('files').click();
document.ondragover = (e) => e.preventDefault();
document.ondrop = (e) => {
  e.preventDefault();
  addFiles(Array.from(e.dataTransfer.files)).catch(fail);
};

function newList(first, { group, initial = '', created, rename, copy } = {}) {
  const input = el('input', {
    placeholder: 'Playlist name',
    maxLength: 70,
    value: initial.slice(0, 70),
  });
  modal(
    text('h2', rename ? 'Rename playlist' : copy ? 'Duplicate playlist' : 'New playlist'),
    input,
    btn(
      rename ? 'Save' : 'Create',
      async () => {
        const name = input.value.trim();
        if (!name) return input.focus();
        if (lists.some((x) => x.id !== rename?.id && x.name.toLowerCase() === name.toLowerCase()))
          throw Error('Choose another playlist name.');
        const id = rename?.id || randomId();
        const template = rename || copy;
        const list = template && (await read('lists', template.id));
        if (template && !list) throw Error('Playlist no longer available.');
        await write([
          'lists',
          id,
          { ...list, id, name, ids: list?.ids || group || (first ? [first] : []) },
        ]);
        dialog.close();
        await refresh();
        if (created) created(id);
        else go('lists', id);
      },
      'primary',
    ),
  );
  input.focus();
}
async function saveTags(song, values) {
  await write(['songs', song.id, { ...song, ...values }]);
  await refresh();
  if (current === song.id) labelPlayer();
}
async function exportMp3(song) {
  if (song.size > 100 * 1024 * 1024) throw Error('Export supports MP3s up to 100 MB.');
  const writer = new ID3Writer(await (await read('bodies', song.id)).arrayBuffer());
  writer.setFrame('TIT2', song.title);
  if (song.artist) writer.setFrame('TPE1', [song.artist]);
  if (song.album) writer.setFrame('TALB', song.album);
  if (song.number) writer.setFrame('TRCK', String(song.number));
  if (song.art)
    writer.setFrame('APIC', {
      type: 3,
      description: 'Cover',
      data: Uint8Array.from(atob(song.art.split(',')[1]), (c) => c.charCodeAt(0)).buffer,
    });
  writer.addTag();
  const name = song.title.replace(/[^\p{L}\p{N} ._-]/gu, '_').slice(0, 80) + ' - tagged.mp3';
  if (native) {
    if (!native.startExport(name)) throw Error('Cannot prepare export.');
    try {
      const bytes = new Uint8Array(writer.arrayBuffer);
      for (let n = 0; n < bytes.length; n += 24576)
        if (!native.appendExport(btoa(String.fromCharCode(...bytes.subarray(n, n + 24576)))))
          throw Error('Export failed.');
      if (!native.finishExport()) throw Error('Could not open document picker.');
    } catch (e) {
      native.cancelExport();
      throw e;
    }
  } else {
    const url = URL.createObjectURL(writer.getBlob());
    el('a', { href: url, download: name }).click();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }
}
function edit(song) {
  const fields = ['title', 'artist', 'album'].map((k) =>
    el('input', { value: song[k], maxLength: 250 }),
  );
  const image = el('img', {
    src: song.art || (integrated ? '/icon-192.png' : 'icon.png'),
    alt: 'Artwork',
  });
  let art = song.art;
  const picker = el('input', {
    type: 'file',
    accept: 'image/jpeg,image/png,image/webp',
    onchange: async () => {
      try {
        if (picker.files[0]) image.src = art = await cover(picker.files[0]);
      } catch (e) {
        alert(e.message);
      }
    },
  });
  const data = () => ({
    title: fields[0].value.trim() || song.title,
    artist: fields[1].value.trim(),
    album: fields[2].value.trim(),
    art,
  });
  const list = selected();
  const buttons = lists.map((x) => {
    const has = x.ids.includes(song.id);
    return btn((has ? 'Remove from ' : 'Add to ') + x.name, async () => {
      const ids = has ? x.ids.filter((id) => id !== song.id) : [...x.ids, song.id];
      await write(['lists', x.id, { ...x, ids }]);
      dialog.close();
      await refresh();
    });
  });
  const move = async (n) => {
    const ids = list.ids.slice(),
      i = ids.indexOf(song.id);
    if (i + n < 0 || i + n >= ids.length) return;
    [ids[i], ids[i + n]] = [ids[i + n], ids[i]];
    await write(['lists', list.id, { ...list, ids }]);
    dialog.close();
    await refresh();
  };
  modal(
    text('h2', 'Track details'),
    text('small', song.name + ' · ' + sizes(song.size)),
    studio
      ? btn('Open in media editor', () => {
          dialog.close();
          return studio.library(song);
        })
      : null,
    image,
    el('label', {}, 'Change cover', picker),
    fields.map((f, i) => el('label', {}, ['Title', 'Artist', 'Album'][i], f)),
    btn(
      'Save details',
      async () => {
        await saveTags(song, data());
        dialog.close();
      },
      'primary',
    ),
    /\.mp3$/i.test(song.name)
      ? btn('Export tagged MP3 copy', () => exportMp3({ ...song, ...data() }))
      : null,
    text(
      'small',
      'Edits are stored in this library. Export writes the displayed tags and cover to a new file.',
    ),
    text('strong', 'Playlists'),
    list
      ? block(
          'row',
          btn('Move up', () => move(-1)),
          btn('Move down', () => move(1)),
        )
      : null,
    buttons,
    btn('+ New playlist', () => newList(song.id)),
    btn(
      'Remove offline copy',
      async () => {
        if (
          !confirm(
            'Move this library copy to the recycle bin? Restore it in Storage. The original file stays in place.',
          )
        )
          return;
        if (current === song.id) stop();
        await write(
          ['songs', song.id],
          [
            'trash',
            song.id,
            {
              ...song,
              removed: Date.now(),
              positions: lists
                .filter((l) => l.ids.includes(song.id))
                .map((l) => [l.id, l.ids.indexOf(song.id)]),
            },
          ],
          ...lists
            .filter((x) => x.ids.includes(song.id))
            .map((x) => ['lists', x.id, { ...x, ids: x.ids.filter((id) => id !== song.id) }]),
        );
        dialog.close();
        await refresh();
      },
      'bad',
    ),
  );
}

let current = null,
  order = [],
  url = '',
  ticket = 0;
let songIndex = new Map();
const songById = (id) => songIndex.get(id);
function labelPlayer() {
  const s = songById(current);
  updatePlayer(s);
  $('playing').textContent = s?.title || '';
  $('by').textContent = s ? [s.artist, s.album].filter(Boolean).join(' · ') : '';
  document
    .querySelectorAll('.track')
    .forEach((t) => t.classList.toggle('active', t.dataset.id === current));
}
function remember() {
  if (current && media.currentTime > 0) {
    const pos = media.ended || media.duration - media.currentTime < 2 ? 0 : media.currentTime;
    localStorage.setItem(current, String(pos));
  }
}
function stop() {
  watch.reset();
  clearDeck();
  native?.playback?.('', '', false);
  remember();
  ticket++;
  current = null;
  media.pause();
  media.removeAttribute('src');
  media.load();
  const old = url;
  if (old) setTimeout(() => URL.revokeObjectURL(old), 1500);
  url = '';
  $('player').hidden = true;
  labelPlayer();
}
async function play(id, sequence) {
  if (!songById(id)) return;
  if (sequence) order = sequence;
  stop();
  if (localStorage.getItem('hub-eq') === 'on') enableEQ();
  const request = ticket,
    body = await read('bodies', id);
  if (!body || ticket !== request) return;
  current = id;
  labelPlayer();
  $('player').hidden = false;
  $('player').classList.toggle('video', songById(id).video);
  counted = false;
  media.src = url = URL.createObjectURL(body);
  media.currentTime = Number(localStorage.getItem(id)) || 0;
  try {
    await media.play();
  } catch (err) {
    if (ticket === request)
      note(
        err.name === 'NotAllowedError'
          ? 'Press play to start.'
          : 'This device cannot play this format. Try another file.',
      );
  }
}
function step(delta, auto = false) {
  const ids = order.filter(songById),
    idx = ids.indexOf(current) + delta;
  if (!ids.length || (auto && repeat === 'off' && idx >= ids.length)) return;
  play(ids[(idx + ids.length) % ids.length]).catch(fail);
}
$('close').onclick = () => {
  sheet.hidden = true;
  stop();
};
$('prev').onclick = () => step(-1);
$('next').onclick = () => step(1);
let repeat = 'off';
$('loop').onclick = () => {
  repeat = { off: 'all', all: 'one', one: 'off' }[repeat];
  media.loop = repeat === 'one';
  $('loop').textContent = 'Repeat · ' + repeat;
  $('loop').setAttribute('aria-pressed', String(repeat !== 'off'));
};
window.addEventListener('pagehide', remember);
setInterval(remember, 5000);

function go(tab, id = null) {
  if (view === 'documents') files.forget();
  if (view === 'studio') studio.pause();
  if (tab === 'studio') stop();
  if (tab !== 'transfers') requested = '';
  resetSelection();
  view = tab;
  listId = id;
  search = '';
  kind = 'all';
  sort = id ? 'custom' : 'recent';
  note('');
  render();
  if (home) {
    if (tab === 'home') home.restore();
    else window.scrollTo(0, 0);
  }
}
const tabs = { library: 'Library', lists: 'Playlists', transfers: 'Transfers' };
const books = manga({
  el,
  block,
  text,
  btn,
  subscriptions: follows({
    el,
    block,
    text,
    btn,
    note,
    integrated,
    review(link) {
      books.back();
      if (integrated) parent.postMessage({ action: 'chapter', link }, location.origin);
      else {
        go('internet');
        direct.chapter(link);
      }
    },
  }),
});
const mangaButton = () => {
  if (books.badge) queueMicrotask(books.badge);
  return btn('Manga library', books.shelf, 'manga-button');
};
const direct = downloader({
  mangaButton,
  dialog,
  modal,
  $,
  el,
  block,
  btn,
  text,
  note,
  sizes,
  duration,
  go,
  visible: () => view === 'internet',
  lists: () => lists,
  createList: (initial, created) => newList(null, { initial, created }),
  add: async (blob, name, toList) => {
    if (/\.cbz$/i.test(name)) {
      await addBook(blob, name);
      return true;
    }
    const added = await importFile(blob, name, toList);
    await refresh();
    return added;
  },
});
if (direct) tabs.internet = 'Universal Downloader';
const studio = editor({ $, el, block, btn, text, sizes, read, go, visible: () => view === 'studio' });
if (studio) tabs.studio = 'Media editor';
const files = documents({ $, el, block, btn, text, sizes, visible: () => view === 'documents' });
if (files) tabs.documents = 'Files & PDF';
const photos = native?.openTool ? creative({ $, el, block, btn, text, sizes }) : null;
const scanner = window.HubScans ? scans({ $, el, block, text, btn, sizes }) : null;
const converter = window.HubOffice ? office({ $, el, block, text, btn, sizes }) : null;
const home = native?.openTool
  ? dashboard({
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
      reader: books.shelf,
      openCaptions,
      librarySearch(query) {
        return [
          ...lists
            .filter((l) => normalize(l.name).includes(normalize(query)))
            .slice(0, 5)
            .map((l) => btn('Playlist · ' + l.name, () => go('lists', l.id))),
          ...songs
            .filter((s) => matches(s, query))
            .slice(0, 8)
            .map((s) =>
              btn('Media · ' + s.title, () => {
                go('library');
                return play(s.id, [s.id]);
              }),
            ),
        ];
      },
      direct,
      modal,
    })
  : null;
let requested = '';
if (home)
  window.hubBack = () => {
    if (books.back()) return true;
    if (picking) {
      resetSelection();
      render();
      return true;
    }
    if (view === 'home') return home.clear();
    if (view === 'lists' && listId) go('lists');
    else go('home');
    return true;
  };
for (const tab of Object.keys(tabs)) $(tab).onclick = () => go(tab);
function select(options, value, fn) {
  return el(
    'select',
    {
      ariaLabel: options.all ? 'Filter library' : 'Sort library',
      onchange: (e) => {
        fn(e.target.value);
        tracks();
      },
    },
    Object.entries(options).map(([v, label]) =>
      el('option', { value: v, selected: value === v }, label),
    ),
  );
}
let picking = false;
const picked = new Set();
function resetSelection() {
  picking = false;
  picked.clear();
}
function trackIds() {
  return [...picked].filter((id) => songById(id));
}
async function finishSelection(message) {
  resetSelection();
  dialog.close();
  await refresh();
  note(message);
}
function editOrder(list, transform) {
  return [
    'lists',
    list.id,
    (current) => {
      if (!current) throw Error('Playlist no longer available.');
      return { ...current, ids: transform(current.ids) };
    },
  ];
}
function appendTracks(list, ids) {
  return editOrder(list, (current) => [...new Set([...current, ...ids])]);
}
function addGroup(ids, source = null) {
  const moving = new Set(ids);
  modal(
    text('h2', (source ? 'Move ' : 'Add ') + ids.length + ' to playlist'),
    text('small', 'Existing tracks stay in place. New tracks follow selection order.'),
    source
      ? text(
          'small',
          'Moving removes the selected entries from ' + source.name + '. Files stay offline.',
        )
      : btn('+ New playlist', () => newList(null, { group: ids }), 'primary'),
    lists
      .filter((list) => list.id !== source?.id)
      .map((list) =>
        btn(list.name, async () => {
          if (
            source &&
            !confirm('Move ' + ids.length + ' from ' + source.name + ' to ' + list.name + '?')
          )
            return;
          const changes = [appendTracks(list, ids)];
          if (source)
            changes.push(
              editOrder(source, (current) => {
                const members = new Set(current);
                if (!ids.every((id) => members.has(id)))
                  throw Error('Playlist changed. Select tracks again.');
                return current.filter((id) => !moving.has(id));
              }),
            );
          await write(...changes);
          await finishSelection((source ? 'Moved to ' : 'Updated ') + list.name);
        }),
      ),
  );
}
async function reposition(list, ids, first) {
  const chosen = new Set(ids);
  await write(
    editOrder(list, (current) => {
      const group = current.filter((id) => chosen.has(id));
      const rest = current.filter((id) => !chosen.has(id));
      return first ? group.concat(rest) : rest.concat(group);
    }),
  );
  sort = 'custom';
  await finishSelection(first ? 'Moved to top.' : 'Moved to bottom.');
}
function selectionBar(items) {
  const ids = trackIds(),
    group = ids.map(songById),
    list = selected();
  const total = group.reduce((n, s) => n + s.size, 0);
  const allStars = group.every((s) => s.favorite);
  return block(
    'stack selection',
    block(
      'row',
      text('strong', ids.length + ' selected · ' + sizes(total)),
      btn('Select visible', () => {
        for (const s of items) picked.add(s.id);
        tracks();
      }),
      btn('Clear', () => {
        picked.clear();
        tracks();
      }),
    ),
    ids.length
      ? block(
          'row',
          btn('Add to playlist', () => addGroup(ids), 'primary'),
          btn(allStars ? 'Unfavorite' : 'Favorite', async () => {
            await write(...group.map((s) => ['songs', s.id, { ...s, favorite: !allStars }]));
            await finishSelection('Updated ' + ids.length + ' files.');
          }),
          list && lists.length > 1 ? btn('Move to playlist', () => addGroup(ids, list)) : null,
          list ? btn('Move to top', () => reposition(list, ids, true)) : null,
          list ? btn('Move to bottom', () => reposition(list, ids, false)) : null,
          btn('Save ZIP', () => saveArchive(list?.name || 'Selection', group)),
          list
            ? btn(
                'Remove from playlist',
                async () => {
                  if (
                    !confirm(
                      'Remove ' +
                        ids.length +
                        ' entries from ' +
                        list.name +
                        '? Files stay in your library.',
                    )
                  )
                    return;
                  const target = await read('lists', list.id);
                  if (!target) throw Error('Playlist no longer available.');
                  const removed = new Set(ids);
                  await write([
                    'lists',
                    list.id,
                    { ...target, ids: target.ids.filter((id) => !removed.has(id)) },
                  ]);
                  await finishSelection('Removed from playlist. Files remain offline.');
                },
                'bad',
              )
            : null,
        )
      : text('small', 'Choose tracks in order. Selections stay checked while searching.'),
    ids.length
      ? text(
          'small',
          'ZIP includes original files, playlist details and favorites. Up to 199 files and 512 MB total.',
        )
      : null,
  );
}
const preferenceValues = {
  'hub-theme': ['dark', 'light', 'black'],
  'hub-dock': ['off', 'files', 'lists'],
  'hub-start': ['All', 'Offline', 'Pinned'],
  'hub-compact': ['on', 'off'],
  'hub-ocr': ['eng', 'msa+eng', 'chi_sim+eng'],
  'hub-home': ['Favorites', 'All'],
  'hub-fade': ['0', '2', '4', '6'],
  'hub-eq': ['on', 'off'],
  'remember-downloads': ['off', 'on'],
  'video-format': ['1080', 'exact1080', '720', '480', '360', '1440', '2160', 'mp3', 'm4a', 'original'],
  'hub-accent': ['Mint', 'Sky', 'Peach', 'Lilac', 'Rose', 'Blue', 'Violet', 'Amber'],
};
for (let i = 0; i < 5; i++)
  preferenceValues['hub-band-' + i] = Array.from({ length: 19 }, (_, n) => String(n - 9));
async function profileBackup() {
  const preferences = {};
  for (const key of [
    ...Object.keys(preferenceValues),
    'hub-stars',
    'hub-pins',
    'hub-shortcuts',
    'hub-rate',
  ]) {
    const value = localStorage.getItem(key);
    if (value !== null) preferences[key] = value;
  }
  await saveProfile({
    format: 'hub-playlists-v1',
    preferences,
    lists: lists.map(({ name, ids, folder, missing }) => ({ name, ids, folder, missing })),
    tracks: songs.map(({ id, plays, lastPlayed, favorite }) => ({
      id,
      plays,
      lastPlayed,
      favorite,
      resume: Number(localStorage.getItem(id)) || 0,
      marks: validMarks(JSON.parse(localStorage.getItem('hub-marks-' + id) || '[]')),
    })),
  });
}
async function profileRestore(file) {
  if (file.size > 8 * 1024 ** 2) throw Error('Choose a profile up to 8 MiB.');
  const data = JSON.parse(await file.text());
  if (data.format !== 'hub-playlists-v1' || !data.preferences || !Array.isArray(data.tracks))
    throw Error('Choose a Hub profile.');
  const { ready, skipped } = await previewImport(file, songs);
  const settings = [];
  for (const [k, v] of Object.entries(data.preferences)) {
    if (typeof v !== 'string') continue;
    if (k === 'hub-shortcuts' && /^[\w-]{1,40}(,[\w-]{1,40}){0,20}$/.test(v)) settings.push([k, v]);
    else if (
      k === 'hub-rate' &&
      ['0', '256', '512', '1024', '2048', '4096', '8192', '16384'].includes(v)
    )
      settings.push([k, v]);
    else if (['hub-pins', 'hub-stars'].includes(k)) {
      const pins = JSON.parse(v);
      if (
        Array.isArray(pins) &&
        pins.length <= 200 &&
        pins.every((s) => typeof s === 'string' && /^[\w-]{1,70}$/.test(s))
      )
        settings.push([k, v]);
    } else if (Object.hasOwn(preferenceValues, k) && preferenceValues[k].includes(v))
      settings.push([k, v]);
  }
  const names = new Set(lists.map((l) => l.name.toLowerCase()));
  const changes = ready.map(({ name, ids, folder, missing }) => {
    const id = randomId();
    return ['lists', id, { id, ids, folder, missing, name: uniqueName(name, names) }];
  });
  let matched = 0;
  for (const r of data.tracks) {
    if (!r || typeof r.id !== 'string') continue;
    const song = songById(r.id);
    if (!song) continue;
    matched++;
    if (Number.isFinite(r.resume) && r.resume >= 0 && r.resume < 1e7)
      settings.push([song.id, String(r.resume)]);
    if (Array.isArray(r.marks))
      settings.push(['hub-marks-' + song.id, JSON.stringify(validMarks(r.marks))]);
    const valid = (n) => (Number.isSafeInteger(n) && n > 0 ? n : 0);
    changes.push([
      'songs',
      song.id,
      { ...song, plays: valid(r.plays), lastPlayed: valid(r.lastPlayed), favorite: r.favorite === true },
    ]);
  }
  if (
    !confirm(
      matched +
        ' matching files · ' +
        (data.tracks.length - matched) +
        ' unavailable · ' +
        skipped +
        ' playlist entries skipped. Restore preferences, bookmarks, positions and listening history and add ' +
        ready.length +
        ' playlists?',
    )
  )
    return;
  if (changes.length) await write(...changes);
  for (const [key, value] of settings) localStorage.setItem(key, value);
  dialog.close();
  applyTheme();
  await refresh();
  note('Profile restored. Reopen Hub to apply all settings.');
}
async function storagePanel() {
  const trash = await read('trash'),
    sum = (rows) => sizes(rows.reduce((n, s) => n + s.size, 0));
  const profile = el('input', {
    type: 'file',
    accept: '.json,application/json',
    hidden: true,
    onchange: () => profileRestore(profile.files[0]).catch((e) => alert(e.message)),
  });
  const archive = el('input', {
    type: 'file',
    accept: '.zip,application/zip',
    hidden: true,
    onchange: () => importArchive(archive.files[0]).catch(fail),
  });
  const choose = el('input', { type: 'file', multiple: true, hidden: true });
  choose.setAttribute('webkitdirectory', '');
  choose.onchange = () =>
    browse(
      [...choose.files]
        .filter((f) => supported.test(f.name))
        .map((file) => ({ name: file.name, size: file.size, file })),
    );
  async function folder() {
    const api = window.HubFiles;
    if (!api) return choose.click();
    const before = JSON.parse(api.status());
    if (before.state !== 'idle') throw Error('Finish the current file task first.');
    api.pick('folder');
    for (let i = 0; i < 1200; i++) {
      await new Promise((r) => setTimeout(r, 250));
      const s = JSON.parse(api.status());
      if (s.state !== 'idle') continue;
      if (!dialog.open) return;
      return browse(
        s.items
          .filter((f) => supported.test(f.name) && f.size > 0 && f.size <= 128 * 1024 ** 2)
          .map((f) => ({
            ...f,
            load: async () => {
              const response = await fetch('/library-file/' + f.id, { cache: 'no-store' });
              if (!response.ok) throw Error('Could not read ' + f.name);
              const blob = await response.blob();
              if (blob.size !== f.size) throw Error('File changed. Choose it again.');
              return new File([blob], f.name, { type: mediaType(f.name) });
            },
          })),
      );
    }
  }
  async function restoreSong(entry) {
    const { positions, removed, ...song } = entry;
    if (songById(song.id)) throw Error('Already restored.');
    const changes = [
      ['songs', song.id, song],
      ['trash', song.id],
    ];
    for (const [key, index] of positions) {
      const list = lists.find((l) => l.id === key);
      if (!list || list.ids.includes(song.id)) continue;
      const ids = list.ids.slice();
      ids.splice(index, 0, song.id);
      changes.push(['lists', key, { ...list, ids }]);
    }
    await write(...changes);
    await refresh();
    await storagePanel();
  }
  modal(
    text('h2', 'Storage & backup'),
    text(
      'p',
      'Music ' +
        sum(songs.filter((s) => !s.video)) +
        ' · Video ' +
        sum(songs.filter((s) => s.video)) +
        ' · Bin ' +
        sum(trash),
    ),
    choose,
    btn('Browse media folder', folder),
    text(
      'small',
      'Android shows selected files and the top level of selected folders in Files & PDF. Up to 200 items, 128 MiB each.',
    ),
    btn('Clear cached artwork', async () => {
      const rows = songs.filter((s) => s.art);
      if (!rows.length || !confirm('Clear cached thumbnails? Your audio and video files stay intact.'))
        return;
      await write(...rows.map((s) => ['songs', s.id, { ...s, art: '' }]));
      dialog.close();
      await refresh();
    }),
    text('h3', 'Backup & restore'),
    text(
      'small',
      'Save media and profile separately. Restore the ZIP first, then the profile for playlists, favorites, listening history and preferences. Credentials are excluded. For large libraries use Select to export smaller ZIPs.',
    ),
    profile,
    archive,
    block(
      'row',
      btn('Back up media ZIP', () => saveArchive('Library', songs)),
      btn('Save profile', profileBackup),
      btn('Restore media ZIP', () => archive.click()),
      btn('Restore profile', () => profile.click()),
    ),
    text('h3', 'Recycle bin · ' + trash.length),
    text('small', 'Removed copies use space until you empty the bin.'),
    trash.map((s) =>
      block(
        'row',
        text('span', s.name + ' · ' + sizes(s.size)),
        btn('Restore', () => restoreSong(s)),
      ),
    ),
    trash.length
      ? btn(
          'Empty recycle bin',
          async () => {
            if (!confirm('Permanently remove these offline copies and their lyrics?')) return;
            const changes = [];
            for (const s of trash)
              if (!(await read('songs', s.id)))
                changes.push(['trash', s.id], ['bodies', s.id], ['lyrics', s.id]);
            if (changes.length) await write(...changes);
            await storagePanel();
          },
          'bad',
        )
      : null,
  );
}
function browse(entries) {
  const status = text('small', entries.length + ' media files'),
    panel = block('stack'),
    query = el('input', { type: 'search', placeholder: 'Filter by file name' });
  const rows = entries.map((f) => ({
    ...f,
    check: el('input', { type: 'checkbox', checked: true }),
    tag: text('small', ''),
  }));
  const visible = () => rows.filter((r) => r.name.toLowerCase().includes(query.value.toLowerCase()));
  query.oninput = () =>
    panel.replaceChildren(
      ...visible().map((r) =>
        el('label', { className: 'row' }, r.check, r.name + ' · ' + sizes(r.size), r.tag),
      ),
    );
  query.oninput();
  let busy = false;
  async function scan(add) {
    if (busy) return;
    busy = true;
    try {
      const seen = new Set(songs.map((s) => s.id));
      let dupes = 0,
        added = 0;
      const selected = visible().filter((r) => r.check.checked);
      for (const [i, r] of selected.entries()) {
        if (!dialog.open || !panel.isConnected) return;
        status.textContent = i + 1 + ' / ' + selected.length + ' · ' + r.name;
        const file = r.file || (await r.load());
        if (add) {
          if (await importFile(file, r.name, null)) {
            added++;
            r.tag.textContent = 'Added';
            continue;
          }
        } else {
          const { id } = await fingerprint(file);
          if (!seen.has(id)) {
            seen.add(id);
            r.tag.textContent = 'New';
            continue;
          }
        }
        r.check.checked = false;
        r.tag.textContent = 'Duplicate';
        dupes++;
      }
      status.textContent = dupes + ' duplicates skipped · ' + added + ' added';
    } finally {
      busy = false;
      if (add) await refresh();
    }
  }
  modal(
    text('h2', 'Media folder'),
    query,
    status,
    block(
      'row',
      btn('Find duplicates', () => scan(false)),
      btn('Import checked', () => scan(true), 'primary'),
    ),
    panel,
  );
}

function randomId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) =>
    b.toString(16).padStart(2, '0'),
  ).join('');
}
async function saveArchive(name, group) {
  const controller = new AbortController();
  const label = text('small', 'Preparing ZIP…');
  modal(text('h2', 'Save ZIP'), label);
  const abort = () => controller.abort();
  dialog.addEventListener('close', abort, { once: true });
  try {
    await exportZip(name, group, read, (message) => (label.textContent = message), controller.signal);
    note('ZIP prepared. Choose where to save it.');
  } catch (e) {
    if (controller.signal.aborted) note('Export cancelled.');
    else fail(e);
  } finally {
    dialog.removeEventListener('close', abort);
    if (dialog.contains(label)) dialog.close();
  }
}
function uniqueName(name, names) {
  let unique = name;
  for (let n = 2; names.has(unique.toLowerCase()); n++) {
    const suffix = ' (' + n + ')';
    unique = name.slice(0, 70 - suffix.length) + suffix;
  }
  names.add(unique.toLowerCase());
  return unique;
}

async function importArchive(file) {
  const controller = new AbortController();
  const { signal } = controller;
  const status = el('p', { role: 'status' }, 'Reading playlist…');
  modal(text('h2', 'Import playlist ZIP'), status);
  let archive;
  dialog.addEventListener(
    'close',
    () => {
      controller.abort();
      archive?.close();
    },
    { once: true },
  );
  try {
    archive = await openPlaylistZip(file, supported, signal);
    if (signal.aborted) return archive.close();
    const name = uniqueName(archive.name, new Set(lists.map((l) => l.name.toLowerCase())));
    const destination = el(
      'select',
      { onchange: update },
      el('option', { value: '' }, 'New playlist · ' + name),
      lists
        .slice()
        .sort((a, b) => a.name.localeCompare(b.name))
        .map((list) => el('option', { value: list.id }, list.name)),
    );
    const target = () => lists.find((list) => list.id === destination.value);
    const hint = text('small', '');
    const selected = new Set(archive.rows);
    const chosen = () => archive.rows.filter((row) => selected.has(row));
    const submit = btn(
      'Import selected',
      async () => {
        const rows = chosen();
        if (!rows.length) return;
        const list = target();
        const id = list?.id || randomId();
        const progress = el('progress', { value: 0, max: rows.reduce((n, r) => n + r.size, 0) });
        modal(
          text('h2', 'Importing ' + (list?.name || name)),
          progress,
          status,
          text('small', 'Close to cancel before saving.'),
        );
        let completed = 0,
          reused = 0;
        const changes = [];
        try {
          for (const [i, row] of rows.entries()) {
            signal.throwIfAborted();
            status.textContent = 'Checking ' + (i + 1) + ' of ' + rows.length + ' · ' + row.name;
            const body = await row.read(mediaType(row.name), (n) => (progress.value = completed + n));
            completed += row.size;
            const existing = await read('songs', row.id);
            if (row.lyrics && !(await read('lyrics', row.id))) {
              const { lrc, offsetMs } = parseLyrics(await row.lyrics());
              changes.push([
                'lyrics',
                row.id,
                {
                  trackId: row.id,
                  lrc,
                  offsetMs,
                  updatedAt: Date.now() / 1000,
                  source: 'manual',
                  local: true,
                },
              ]);
            }
            if (existing) {
              if (existing.size !== row.size) throw Error('Existing file size does not match.');
              reused++;
              continue;
            }
            const song = {
              id: row.id,
              name: row.name,
              size: row.size,
              origins: [],
              added: Date.now(),
              ...(await describe(body, row.name)),
              ...row.tags,
            };
            changes.push(['trash', row.id], ['songs', row.id, song], ['bodies', row.id, body]);
          }
          signal.throwIfAborted();
          if (!dialog.open) return;
          dialog.close();
          // One transaction keeps the playlist and its media together on quota failure.
          const ids = rows.map((r) => r.id);
          await write(...changes, list ? appendTracks(list, ids) : ['lists', id, { id, name, ids }]);
        } catch (error) {
          if (dialog.open && dialog.contains(status)) dialog.close();
          if (signal.aborted && error.name === 'AbortError') return;
          fail(error);
          return;
        }
        await refresh();
        go('lists', id);
        note(rows.length - reused + ' added · ' + reused + ' reused · ' + (list?.name || name));
      },
      'primary',
    );
    function update() {
      const rows = chosen(),
        fresh = rows.filter((r) => !songById(r.id));
      status.textContent =
        rows.length +
        ' selected · ' +
        fresh.length +
        ' new · ' +
        (rows.length - fresh.length) +
        ' already offline · ' +
        sizes(fresh.reduce((n, r) => n + r.size, 0)) +
        ' to add';
      const list = target();
      const members = new Set(list?.ids);
      const additions = rows.filter((r) => !members.has(r.id)).length;
      hint.textContent = list
        ? additions +
          ' to append · ' +
          (rows.length - additions) +
          ' already in playlist. Existing order and local edits stay unchanged.'
        : 'Identical files keep your local edits and favorites.';
      submit.textContent = list ? 'Merge selected' : 'Import selected';
      submit.disabled = !additions;
    }
    const checks = [];
    function selectAll(value) {
      checks.forEach((check, i) => {
        check.checked = value;
        if (value) selected.add(archive.rows[i]);
        else selected.delete(archive.rows[i]);
      });
      update();
    }
    const choices = archive.rows.map((row) => {
      const check = el('input', {
        type: 'checkbox',
        checked: true,
        onchange: () => {
          if (check.checked) selected.add(row);
          else selected.delete(row);
          update();
        },
      });
      checks.push(check);
      return el(
        'label',
        { className: 'row net-toggle' },
        check,
        block(
          'grow',
          text('strong', row.tags?.title || row.name),
          text(
            'small',
            [row.tags?.artist, sizes(row.size), songById(row.id) ? 'Already offline' : 'New']
              .filter(Boolean)
              .join(' · '),
          ),
        ),
      );
    });
    modal(
      text('h2', lists.length ? 'Import ' + archive.name : name),
      lists.length ? el('label', {}, 'Destination playlist', destination) : null,
      hint,
      status,
      block(
        'row',
        submit,
        btn('Select all', () => selectAll(true)),
        btn('Clear', () => selectAll(false)),
      ),
      block('stack archive-choices', ...choices),
    );
    update();
  } catch (error) {
    if (signal.aborted) return;
    dialog.close();
    fail(error);
  }
}
async function restore(file) {
  const { ready, skipped } = await previewImport(file, songs);
  const names = new Set(lists.map((x) => x.name.toLowerCase()));
  const additions = ready.map(({ name, ids, folder, missing }) => {
    return { id: randomId(), name: uniqueName(name, names), ids, folder, missing };
  });
  modal(
    text('h2', 'Review playlists'),
    text('p', additions.length + ' new playlists · ' + skipped + ' skipped entries'),
    text(
      'small',
      'Missing, ambiguous, duplicate and remote entries are skipped. Add the matching media files to this device first. Existing playlists stay unchanged.',
    ),
    additions.slice(0, 30).map((l) => text('strong', l.name + ' · ' + l.ids.length + ' files')),
    additions.length > 30 ? text('small', 'And ' + (additions.length - 30) + ' more') : null,
    additions.length
      ? btn(
          'Import playlists',
          async () => {
            await write(...additions.map((l) => ['lists', l.id, l]));
            dialog.close();
            await refresh();
            go('lists');
            note(additions.length + ' imported · ' + skipped + ' entries skipped.');
          },
          'primary',
        )
      : null,
  );
}
function playlistBrowser(tools, content) {
  const picker = el('input', {
    type: 'file',
    hidden: true,
    accept: 'text/plain,application/zip,.zip,application/json,.json,.m3u,.m3u8,audio/x-mpegurl',
    onchange: () => {
      const file = picker.files[0];
      picker.value = '';
      if (file) (/\.zip$/i.test(file.name) ? importArchive(file) : restore(file)).catch(fail);
    },
  });
  const field = el('input', {
    type: 'search',
    placeholder: 'Search playlists or tracks',
    value: search,
    oninput: () => {
      search = field.value;
      draw();
    },
  });
  tools.append(
    btn('+ New playlist', () => newList(), 'primary'),
    picker,
    btn('Import playlist', () => picker.click()),
  );
  if (lists.length) tools.append(btn('Back up playlists', () => backup(lists)));
  const folder = el(
    'select',
    {},
    el('option', { value: '*' }, 'All folders'),
    el('option', { value: '' }, 'Unfiled'),
    ...[...new Set(lists.map((l) => l.folder).filter(Boolean))]
      .sort()
      .map((name) => el('option', { value: name }, name)),
  );
  folder.setAttribute('aria-label', 'Playlist folder');
  folder.onchange = () => draw();
  if (lists.length) tools.append(field, folder);
  function move(l) {
    const input = el('input', { maxLength: 50, value: l.folder || '', placeholder: 'Folder name' });
    modal(
      text('h2', 'Organize ' + l.name),
      input,
      text('small', 'Use the same name to group playlists. Leave blank to unfile.'),
      btn(
        'Save folder',
        async () => {
          const value = input.value.trim();
          if (value === '*') throw Error('Choose another folder name.');
          await write(['lists', l.id, (row) => ({ ...row, folder: value })]);
          dialog.close();
          await refresh();
        },
        'primary',
      ),
    );
  }
  function draw() {
    const rows = [];
    for (const l of lists.slice().sort((a, b) => a.name.localeCompare(b.name))) {
      if (folder.value !== '*' && folder.value !== (l.folder || '')) continue;
      const files = l.ids.map(songById).filter(Boolean);
      if (
        search &&
        !normalize(l.name).includes(normalize(search)) &&
        !files.some((s) => matches(s, search))
      )
        continue;
      rows.push(
        block(
          'list row',
          artwork(files[0]),
          block(
            'grow',
            text('strong', l.name),
            text('small', files.length + ' files · ' + sizes(files.reduce((n, s) => n + s.size, 0))),
          ),
          btn(l.folder || 'Move to folder', () => move(l)),
          btn('Open', () => go('lists', l.id)),
        ),
      );
    }
    $('stats').textContent = rows.length + ' of ' + lists.length + ' offline playlists';
    content.replaceChildren(
      text(
        'small',
        'Import a Hub ZIP with media, a JSON backup or an M3U playlist. Open a playlist and choose Save playlist ZIP to transfer its files.',
      ),
      ...(rows.length
        ? rows
        : [
            block(
              'box stack',
              text('h2', search ? 'No matching playlists' : 'Build a playlist'),
              text(
                'p',
                search
                  ? 'Try another name or track.'
                  : 'Add tracks from your library or import a Hub ZIP, M3U, M3U8 or JSON backup.',
              ),
            ),
          ]),
    );
  }
  draw();
}

function filtered() {
  const list = selected();
  const items = list ? list.ids.map(songById).filter(Boolean) : songs.slice();
  const assigned = kind === 'unlisted' ? new Set(lists.flatMap((l) => l.ids)) : null;
  const result = items.filter(
    (s) =>
      (kind === 'all' ||
        (kind === 'played' && !!s.lastPlayed) ||
        (kind === 'recentAdds' && s.added >= Date.now() - 14 * 86400000) ||
        (kind === 'rediscover' &&
          s.favorite &&
          (!s.lastPlayed || Date.now() - s.lastPlayed > 30 * 86400000)) ||
        (kind === 'missing' && !artFor(s)) ||
        (kind === 'fresh' && !s.plays) ||
        (kind === 'favorites'
          ? s.favorite
          : kind === 'unlisted'
            ? !assigned.has(s.id)
            : ['video', 'audio'].includes(kind) && s.video === (kind === 'video'))) &&
      (!search || matches(s, search)),
  );
  if (sort === 'plays' || sort === 'lastPlayed') result.sort((a, b) => (b[sort] || 0) - (a[sort] || 0));
  if (sort === 'size') result.sort((a, b) => b.size - a.size);
  if (sort === 'length') result.sort((a, b) => b.seconds - a.seconds);
  if (sort === 'recent') result.sort((a, b) => b.added - a.added);
  if (sort === 'album')
    result.sort(
      (a, b) => a.album.localeCompare(b.album) || a.number - b.number || a.title.localeCompare(b.title),
    );
  if (sort === 'artist' || sort === 'title')
    result.sort((a, b) => a[sort].localeCompare(b[sort]) || a.title.localeCompare(b.title));
  return result;
}
function artwork(s) {
  return artFor(s)
    ? el('img', { className: 'art', alt: '', src: artFor(s), loading: 'lazy' })
    : block('art', s?.video ? '▶' : '♫');
}
function tracks() {
  const items = filtered(),
    ids = items.map((s) => s.id);
  $('stats').textContent =
    items.length + ' files · ' + sizes(items.reduce((n, s) => n + s.size, 0)) + ' offline';
  const rows = items.map((s) => {
    const toggle = () => {
      if (picked.has(s.id)) picked.delete(s.id);
      else picked.add(s.id);
      tracks();
    };
    const star = btn(
      s.favorite ? '♥' : '♡',
      async () => {
        await write(['songs', s.id, { ...s, favorite: !s.favorite }]);
        songs = await read('songs');
        covers.clear();
        for (const song of songs) if (song.art && albumKey(song)) covers.set(albumKey(song), song.art);
        songIndex = new Map(songs.map((s) => [s.id, s]));
        if (view === 'library' || selected()) tracks();
      },
      'star',
    );
    star.setAttribute('aria-label', 'Favorite ' + s.title);
    star.setAttribute('aria-pressed', String(!!s.favorite));
    const t = block(
      'track' + (current === s.id ? ' active' : ''),
      picking
        ? el('input', {
            type: 'checkbox',
            checked: picked.has(s.id),
            ariaLabel: 'Select ' + s.title,
            onchange: toggle,
          })
        : artwork(s),
      block(
        'grow',
        btn((picking ? '' : '▶︎  ') + s.title, picking ? toggle : () => play(s.id, ids), 'name'),
        text(
          'small',
          [s.artist, s.album, duration(s.seconds), s.video ? 'Video' : 'Audio', sizes(s.size)]
            .filter(Boolean)
            .join(' · '),
        ),
      ),
      picking ? text('small', s.name.split('.').pop().toUpperCase()) : star,
      picking ? null : btn('Edit', () => edit(s)),
      picking ? null : btn('•••', () => queueActions(s), 'track-actions'),
    );
    if (picking && picked.has(s.id)) t.classList.add('marked');
    t.dataset.id = s.id;
    return t;
  });
  $('content').replaceChildren(
    ...(picking ? [selectionBar(items)] : []),
    ...(rows.length
      ? rows
      : [
          block(
            'box stack',
            text('h2', search || kind !== 'all' ? 'No matches' : 'Add your first file'),
            text(
              'p',
              search || kind !== 'all'
                ? 'Try a different search or filter.'
                : 'Choose audio or video files from this device, or open Transfers to import Hub downloads.',
            ),
            selected() ? btn('Choose from library', () => chooseSongs(selected())) : null,
          ),
        ]),
  );
}
function chooseSongs(list) {
  const choices = songs
    .filter((s) => !list.ids.includes(s.id))
    .map((s) => [s, el('input', { type: 'checkbox' })]);
  if (!choices.length) return note('No more files to add from the library.');
  const results = block('stack');
  const searchBox = el('input', { type: 'search', placeholder: 'Find tracks to add', oninput: draw });
  const visible = () => choices.filter(([s]) => matches(s, searchBox.value));
  const selectAll = btn('Select all', () => visible().forEach(([, box]) => (box.checked = true)));
  function draw() {
    const shown = visible();
    selectAll.textContent = searchBox.value ? 'Select matches' : 'Select all';
    results.replaceChildren(
      ...shown.map(([s, box]) =>
        el(
          'label',
          { className: 'row' },
          box,
          block('grow', s.title, text('small', s.artist || s.name)),
        ),
      ),
    );
    if (!shown.length) results.append(text('small', 'No matching tracks.'));
  }
  draw();
  modal(
    text('h2', 'Add to ' + list.name),
    searchBox,
    block(
      'row',
      selectAll,
      btn('Clear', () => {
        for (const [, box] of choices) box.checked = false;
      }),
    ),
    results,
    btn(
      'Add selected',
      async () => {
        const updated = await read('lists', list.id);
        if (!updated) throw Error('Playlist no longer available.');
        const additions = choices.filter(([, box]) => box.checked).map(([s]) => s.id);
        const ids = [...new Set([...updated.ids, ...additions])];
        await write(['lists', list.id, { ...updated, ids }]);
        dialog.close();
        await refresh();
      },
      'primary',
    ),
  );
}
function render() {
  const list = selected(),
    tools = $('tools'),
    content = $('content');
  if (listId && !list) listId = null;
  home?.header(view);
  libraryNav(list);
  $('title').textContent =
    list?.name ||
    tabs[view] ||
    (view === 'home'
      ? 'Toolbox'
      : view === 'scans'
        ? 'Scan & read'
        : view === 'office'
          ? 'Document converter'
          : 'Photos & QR');
  for (const tab of Object.keys(tabs)) $(tab).setAttribute('aria-pressed', String(view === tab));
  tools.replaceChildren();
  content.replaceChildren();
  $('add').hidden = ['internet', 'studio', 'documents', 'home', 'photos', 'office', 'scans'].includes(
    view,
  );
  if (view === 'home') return home.render();
  if (view === 'scans') return scanner.render();
  if (view === 'office') return converter.render();
  if (view === 'photos') return photos.render();
  if (view === 'documents') return files.render();
  if (view === 'studio') return studio.render();
  if (view === 'internet') return direct.render();
  if (view === 'transfers') return transfers();
  if (view === 'lists' && !list) return playlistBrowser(tools, content);
  if (list)
    tools.append(
      btn('All playlists', () => go('lists')),
      btn('Add from library', () => chooseSongs(list)),
      ...(list.ids.length
        ? [
            btn('Save playlist ZIP', () =>
              saveArchive(list.name, list.ids.map(songById).filter(Boolean)),
            ),
            btn('Export M3U8', () => exportList(list.name, list.ids.map(songById).filter(Boolean))),
          ]
        : []),
      btn('Rename', () => newList(null, { initial: list.name, rename: list })),
      btn('Duplicate', () => newList(null, { initial: list.name.slice(0, 63) + ' (copy)', copy: list })),
      btn(
        'Delete playlist',
        async () => {
          if (!confirm('Delete this playlist? The files will stay in your library.')) return;
          await write(['lists', list.id]);
          await refresh();
          go('lists');
        },
        'bad',
      ),
    );
  if (!list) tools.append(mangaButton(), btn('Storage', storagePanel));
  tools.append(
    block(
      'row library-options',
      el('input', {
        type: 'search',
        placeholder: 'Search title, artist, album or file',
        value: search,
        oninput: (e) => {
          search = e.target.value.toLowerCase().trim();
          tracks();
        },
      }),
      select(
        {
          all: 'All media',
          audio: 'Music',
          video: 'Video',
          played: 'Listening history',
          fresh: 'Never played',
          recentAdds: 'Added in 14 days',
          rediscover: 'Forgotten favorites',
          missing: 'Missing artwork',
          favorites: 'Favorites',
          ...(!list ? { unlisted: 'No playlist' } : {}),
        },
        kind,
        (v) => (kind = v),
      ),
      select(
        {
          ...(list ? { custom: 'Playlist order' } : {}),
          recent: 'Newest first',
          lastPlayed: 'Recently played',
          plays: 'Most played',
          size: 'Largest first',
          length: 'Longest first',
          title: 'Title',
          artist: 'Artist',
          album: 'Album order',
        },
        sort,
        (v) => (sort = v),
      ),
      btn(
        picking ? 'Done' : 'Select',
        () => {
          if (picking) resetSelection();
          else picking = true;
          render();
        },
        picking ? 'primary' : '',
      ),
    ),
  );
  tracks();
}

const api = '/api/download-history',
  chunk = 2 * 1024 * 1024;
let remoteLists = [],
  history = [],
  pending = [],
  busy = false,
  connected = false,
  port = localStorage.getItem('port') || '8765';
const keyOf = (r) => r.job + '-' + r.id;
const same = (x, y) => keyOf(x) === keyOf(y) && x.name === y.name && x.size === y.size;
const headers = () => (native || integrated ? {} : { 'X-Hub-Address': port });
const localPort = (address) => /^\d{4,5}$/.test(address) && +address >= 1024 && +address <= 65535;
function repaint() {
  if (view === 'transfers') render();
}
async function connect(address, pin, tail = '') {
  if (busy) return;
  if (
    !native &&
    !integrated &&
    !localPort(address) &&
    (!/^http:\/\/[\d.]+:\d{4,5}\/?$/.test(address) || !/^\d{12}$/.test(pin))
  )
    throw Error('Enter a local port, or a trusted Wi-Fi address and 12-digit PIN.');
  if (native && address != null) {
    if (!(native.connectDual ? native.connectDual(address, tail, pin) : native.connect(address, pin)))
      throw Error('Use the private Wi-Fi URL and 12-digit PIN shown by Hub.');
    localStorage.setItem('address', address);
    localStorage.setItem('tailscale', tail);
  } else if (!integrated && !native) {
    port = address.replace(/\/$/, '');
    localStorage.setItem('port', port);
  }
  history = [];
  connected = false;
  note('Reading Hub history…');
  try {
    const request = headers();
    if (!native && !integrated && !localPort(port)) request['X-Hub-Pin'] = pin;
    const res = await fetch(api, { headers: request, cache: 'no-store' });
    if (res.status === 401) throw Error('Check the pairing code and try again.');
    if (!res.ok) throw Error();
    history = (await res.json()).filter(
      (r) =>
        r.available &&
        supported.test(r.name) &&
        /^[a-f0-9]{32}$/.test(r.job) &&
        Number.isSafeInteger(r.id) &&
        r.id > 0 &&
        Number.isSafeInteger(r.size) &&
        r.size > 0,
    );
    remoteLists = [];
    if (native || integrated) {
      try {
        const manifest = await (await fetch('/api/library/sync-manifest', { cache: 'no-store' })).json();
        const hashes = new Map(manifest.tracks.map((t) => [t.job + '-' + t.track_id, t.sha256]));
        for (const row of history) row.sha256 = hashes.get(keyOf(row));
        remoteLists = manifest.playlists;
        lyricStamps = manifest.lyrics || {};
        for (const song of songs) await pullLyrics(song.id).catch(() => {});
      } catch {} // Older hosts support history only.
    }
    connected = true;
    note(history.length + ' available media files.');
  } catch (e) {
    note(
      e.message.includes('pairing')
        ? e.message
        : 'Cannot reach Hub. Check sharing, network and port. You can also use Add files.',
    );
  }
  repaint();
}
function openLaptop(id) {
  const tool = typeof id === 'string' ? id : '';
  if (native.paired?.()) {
    if (tool) native.openTool(tool);
    else native.laptopTools();
  } else {
    requested = tool;
    go('transfers');
    note('On the laptop, enable Phone sharing. Enter the address and PIN here.');
  }
}
if (native?.phoneTools && !home) {
  const shortcuts = block(
    'row shortcuts',
    btn('Phone tools', () => native.phoneTools()),
    btn('Laptop tools', openLaptop, 'primary'),
  );
  document.querySelector('header').prepend(shortcuts);
}
function transfers() {
  $('stats').textContent = pending.length + ' unfinished · ' + history.length + ' available';
  const address = el('input', {
    className: 'grow',
    value: native ? localStorage.getItem('address') || '' : port,
    placeholder: native ? 'http://192.168.1.10:54321/' : '8765',
    disabled: busy,
  });
  const tail = el('input', {
    className: 'grow',
    placeholder: 'https://host.tailnet.ts.net:8770',
    value: localStorage.getItem('tailscale') || '',
    disabled: busy,
  });
  const pin = el('input', {
    type: 'password',
    inputMode: 'numeric',
    autocomplete: 'off',
    maxLength: 12,
    placeholder: '12-digit PIN',
    disabled: busy,
  });
  const load = btn(
    native ? 'Pair & load' : 'Load history',
    async () => {
      const code = pin.value;
      pin.value = '';
      load.disabled = address.disabled = pin.disabled = true;
      try {
        await connect(address.value.trim(), code, tail.value.trim());
        if (connected && requested && native?.paired?.() && view === 'transfers') {
          const selected = requested;
          requested = '';
          native.openTool(selected);
        }
      } finally {
        load.disabled = address.disabled = pin.disabled = false;
      }
    },
    'primary',
  );
  load.disabled = busy;
  if (!native) {
    const toggle = () => (pin.hidden = localPort(address.value.trim()));
    address.oninput = toggle;
    toggle();
  }
  if (integrated) {
    const reload = btn('Refresh downloads', () => connect());
    reload.disabled = busy;
    $('tools').append(
      reload,
      text('small', 'Save available Hub downloads on this device before they expire.'),
    );
  } else
    $('tools').append(
      block(
        'box stack grow',
        text('strong', native ? 'Laptop phone sharing' : 'Local port or phone sharing URL'),
        text(
          'p',
          native
            ? 'Use the address and PIN from your laptop on trusted Wi-Fi only. The connection uses unencrypted HTTP.'
            : 'Enter the local Hub port or paste the phone sharing URL and enter the PIN. Use trusted Wi-Fi only. HTTP is unencrypted.',
        ),
        ...(native?.connectDual
          ? [
              text('small', 'Tailscale Serve URL (optional). Leave PIN blank for Tailscale only.'),
              tail,
              text('small', 'Home LAN URL'),
            ]
          : []),
        block('row', address, pin, load),
        text(
          'small',
          native
            ? 'Keep the Hub running during transfers. Reopen Media to finish saving background transfers offline.'
            : 'Keep both apps open during transfers. You can minimize Media.',
        ),
      ),
    );
  if (native?.paired?.()) {
    const refreshButton = btn('Refresh downloads', () => connect());
    const disconnect = btn('Disconnect', () => {
      native.disconnect();
      connected = false;
      history = [];
      note('Laptop disconnected.');
      render();
    });
    disconnect.disabled = refreshButton.disabled = busy;
    $('tools').append(btn('Open laptop tools', openLaptop, 'primary'), refreshButton, disconnect);
  }
  const content = $('content');
  for (const q of pending) {
    const can = history.some((r) => same(q, r));
    if (native) q.offset = Math.max(native.partial(keyOf(q)), native.status(keyOf(q), q.size));
    const run = btn(q.offset ? 'Resume' : 'Retry', () => runQueue([q]));
    run.disabled = busy || !can;
    const remove = btn('Discard', () => clearRow(q), 'bad');
    remove.disabled = busy;
    content.append(
      block(
        'box stack',
        text('strong', q.name),
        el('progress', { id: 'p' + q.id, max: q.size, value: q.offset }),
        block(
          'row',
          el(
            'small',
            { id: 'l' + q.id, className: 'grow' },
            sizes(q.offset) +
              ' of ' +
              sizes(q.size) +
              (can ? '' : ' · Load the same Hub history to resume'),
          ),
          run,
          remove,
        ),
      ),
    );
  }
  const seen = new Set(songs.map((s) => s.id));
  for (const row of pending) if (row.sha256) seen.add(row.sha256);
  const available = history.filter((r) => {
    if (pending.some((x) => same(r, x))) return false;
    if (!r.sha256) return !songs.some((s) => s.origins.includes(keyOf(r)));
    if (seen.has(r.sha256)) return false;
    seen.add(r.sha256);
    return true;
  });
  if (integrated && lists.length)
    content.append(
      block(
        'box stack',
        text('strong', 'Share playlist order with paired devices'),
        text(
          'small',
          'Only titles and track hashes are published. Files must be available in download history or already on the device.',
        ),
        ...lists.map((list) =>
          btn('Publish ' + list.name, async () => {
            const res = await fetch('/api/library/playlists', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ name: list.name, ids: list.ids }),
            });
            if (!res.ok) throw Error('Could not share playlist.');
            await connect();
          }),
        ),
      ),
    );
  if (connected)
    for (const list of remoteLists) {
      const missing = available.filter((row) => list.ids.includes(row.sha256));
      const box = block(
        'box stack',
        text('strong', list.name + ' · ' + (missing.length ? 'Hub Only' : 'Cached on Device')),
        btn('Download Playlist to Device', async () => {
          if (busy) return;
          if (missing.length) await runQueue(missing.map((r) => ({ ...r, offset: 0 })));
          const ids = list.ids.filter((id) => songs.some((s) => s.id === id));
          if (!ids.length) return note('Files unavailable. Refresh Hub downloads.');
          const id = 'shared-' + list.id;
          await write(['lists', id, { id, name: list.name + ' · Hub', ids }]);
          await refresh();
          go('lists', id);
          note(ids.length + ' of ' + list.ids.length + ' available offline.');
        }),
      );
      if (integrated)
        box.append(
          btn('Stop sharing', async () => {
            await fetch('/api/library/playlists/' + list.id, { method: 'DELETE' });
            await connect();
          }),
        );
      content.append(box);
    }
  if (available.length) {
    const checks = available.map((r) => [r, el('input', { type: 'checkbox', disabled: busy })]);
    const all = btn('Select all', () => checks.forEach(([, c]) => (c.checked = true)));
    const start = btn(
      'Download selected',
      async () => {
        const rows = checks.filter(([, c]) => c.checked).map(([r]) => ({ ...r, offset: 0 }));
        if (!rows.length) return note('Select the files you want to save offline.');
        await runQueue(rows);
      },
      'primary',
    );
    all.disabled = start.disabled = busy;
    content.append(block('row', all, start));
    for (const [r, c] of checks)
      content.append(
        el(
          'label',
          { className: 'list row' },
          c,
          artwork({ video: videoName.test(r.name) }),
          block('grow', text('strong', r.name), text('small', sizes(r.size) + ' · ' + r.day)),
        ),
      );
  } else if (!pending.length)
    content.append(
      block(
        'box stack',
        text('h2', connected ? 'No new media' : 'Import completed downloads'),
        text(
          'p',
          'Only available audio and video files are shown. Import your own files before temporary downloads expire.',
        ),
      ),
    );
  const recent = songs
    .filter((s) => s.origins.length)
    .sort((a, b) => b.added - a.added)
    .slice(0, 10);
  if (recent.length) {
    content.append(text('h2', 'Saved from Hub'));
    for (const s of recent)
      content.append(
        block(
          'track',
          artwork(s),
          block(
            'grow',
            btn(
              '▶︎  ' + s.title,
              () =>
                play(
                  s.id,
                  recent.map((item) => item.id),
                ),
              'name',
            ),
            text('small', [s.artist, s.album, sizes(s.size)].filter(Boolean).join(' · ')),
          ),
          btn('Edit', () => edit(s)),
        ),
      );
  }
}
async function clearRow(q) {
  const key = keyOf(q);
  if (native) native.clear(key);
  const changes = [['queue', key]];
  if (!native) for (let off = 0; off < q.offset; off += chunk) changes.push(['parts', key + '-' + off]);
  await write(...changes);
  pending = await read('queue');
  repaint();
}
function progress(q, n) {
  const bar = $('p' + q.id),
    label = $('l' + q.id);
  if (bar) bar.value = n;
  if (label) label.textContent = sizes(n) + ' of ' + sizes(q.size);
  report('Progress ' + Math.floor((100 * n) / q.size) + '%');
}
async function desktopCopy(q) {
  const key = keyOf(q),
    parts = [];
  for (let pos = 0; pos < q.offset; pos += chunk) {
    const part = await read('parts', key + '-' + pos);
    if (!part) throw Error('Missing checkpoint. Discard this transfer and restart it.');
    parts.push(part);
  }
  while (q.offset < q.size) {
    const start = q.offset,
      end = Math.min(start + chunk, q.size) - 1;
    const res = await fetch(api + '/' + q.id + '/file', {
      headers: { ...headers(), Range: 'bytes=' + start + '-' + end },
      cache: 'no-store',
    });
    if (
      res.status !== 206 ||
      res.headers.get('Content-Range') !== 'bytes ' + start + '-' + end + '/' + q.size
    )
      throw Error('Hub did not return the requested file range. Reload history or use Add files.');
    const data = await res.blob();
    if (data.size !== end - start + 1) throw Error('Transfer interrupted. Resume to try again.');
    const updated = { ...q, offset: end + 1 };
    await write(['parts', key + '-' + start, data], ['queue', key, updated]);
    q.offset = updated.offset;
    parts.push(data);
    progress(q, q.offset);
  }
  return new Blob(parts, { type: parts[0].type });
}
async function androidCopy(q) {
  const key = keyOf(q);

  while (true) {
    const n = native.status(key, q.size);
    if (n < 0) throw Error('Transfer paused. Pair again to resume.');
    q.offset = n;
    progress(q, n);
    if (n === q.size) break;
    if (n > q.size) throw Error('Unexpected length. Discard and retry.');
    await new Promise((resolve) => setTimeout(resolve, 700));
  }
  const res = await fetch('/saved/' + key, { cache: 'no-store' });
  if (!res.ok) throw Error('Could not open the completed transfer.');
  return res.blob();
}
async function runQueue(rows, recover = false) {
  if (busy) return;
  busy = true;
  try {
    if (!recover && rows.some((q) => !history.some((x) => same(x, q))))
      throw Error('Reload the original Hub history first.');
    if (!recover) await write(...rows.map((q) => ['queue', keyOf(q), q]));
    pending = await read('queue');
    repaint();
    if (native && !recover) {
      const batch = rows.map((q) => ({ key: keyOf(q), size: q.size, name: q.name }));
      if (!native.download(JSON.stringify(batch)))
        throw Error('Unable to start the transfer. Reconnect and try again.');
    }
    let added = 0;
    for (const q of rows) {
      note('Saving ' + q.name);
      const blob = native ? await androidCopy(q) : await desktopCopy(q);
      if (blob.size !== q.size) throw Error('Incomplete file. Try resuming.');
      if (await importFile(blob, q.name, null, keyOf(q), q.sha256)) added++;
      if (q.sha256) await pullLyrics(q.sha256).catch(() => {});
      await clearRow(q);
      await refresh();
    }
    const msg = added + ' saved offline · ' + (rows.length - added) + ' duplicates skipped';
    note(msg);
    report(msg);
  } catch (e) {
    fail(e);
    report('Transfer paused');
  } finally {
    busy = false;
    pending = await read('queue');
    repaint();
  }
}
async function start() {
  db = await openDB();
  pending = await read('queue');
  await refresh();
  if (native) {
    const ready = pending.filter((q) => native.status(keyOf(q), q.size) >= 0);
    if (ready.length) await runQueue(ready, true);
  }
  async function fromHistory(id) {
    if (integrated && id?.store === 'books') return books.shelf();
    if (integrated && id?.store === 'captions') return openCaptions();
    if (integrated && id?.store === 'comic' && Number.isSafeInteger(id.key) && /\.cbz$/i.test(id.name)) {
      note('Saving chapter offline…');
      const r = await fetch('/api/download-history/' + id.key + '/file', { cache: 'no-store' });
      if (!r.ok || Number(r.headers.get('Content-Length')) > 512 * 1048576)
        throw Error('Chapter unavailable or too large.');
      await addBook(await r.blob(), id.name);
      note('Chapter saved to Manga library.');
      return books.shelf();
    }
    if (id?.store === 'lists' && lists.some((l) => l.id === id.key)) return go('lists', id.key);
    if (id?.store === 'songs' && songById(id.key)) {
      go('library');
      return play(id.key, [id.key]);
    }
    if (Array.isArray(id)) {
      if (busy || !id.length || id.length > 200 || !id.every(Number.isSafeInteger))
        return note('Check the batch or wait for current transfers.');
      go('transfers');
      await connect();
      if (!connected) return;
      const rows = id.map((key) => history.find((r) => r.id === key)).filter(Boolean);
      const songFor = (row) =>
        songs.find((s) => (row.sha256 ? s.id === row.sha256 : s.origins.includes(keyOf(row))));
      const missing = rows
        .filter((row) => !songFor(row))
        .map((row) => pending.find((q) => same(q, row)) || { ...row, offset: 0 });
      if (missing.length) await runQueue(missing);
      const saved = rows
        .map(songFor)
        .filter(Boolean)
        .map((song) => song.id);
      if (!saved.length) return note('No files available. Check Transfers.');
      const append = async (key) => {
        const list = await read('lists', key);
        if (!list) throw Error('Playlist unavailable.');
        await write(['lists', key, { ...list, ids: [...new Set([...list.ids, ...saved])] }]);
        dialog.close();
        await refresh();
        go('lists', key);
      };
      modal(
        text('h2', 'Add to playlist'),
        text('small', saved.length + ' of ' + id.length + ' available offline'),
        btn(
          'New playlist',
          () => newList(null, { created: (key) => append(key).catch(fail) }),
          'primary',
        ),
        ...lists.map((list) => btn(list.name, () => append(list.id))),
      );
      return;
    }
    if (!Number.isSafeInteger(id)) return;
    go('transfers');
    if (busy) return note('Wait for the current transfer to finish.');
    await connect();
    if (!connected) return;
    const row = history.find((r) => r.id === id);
    if (!row) return note('File unavailable or expired.');
    if (songs.some((s) => (row.sha256 ? s.id === row.sha256 : s.origins.includes(keyOf(row)))))
      return note('Already saved in this library.');
    await runQueue([pending.find((q) => same(q, row)) || { ...row, offset: 0 }]);
  }
  if (native)
    window.returnFromTools = (action) => {
      if (action === 'library') return home ? go('home') : undefined;
      if (action === 'pair') return go('transfers');
      fromHistory(Number(action)).catch(fail);
    };
  if (integrated) {
    addEventListener('message', ({ source, origin, data }) => {
      if (source === parent && origin === location.origin && data?.action === 'import')
        fromHistory(data.id).catch(fail);
    });
    parent.postMessage({ action: 'ready' }, location.origin);
  }
  direct?.start();
  window.receiveScan = () => {
    if (scanner && native?.takeScan?.()) {
      scanner.select('ocr');
      go('scans');
    }
  };
  window.receiveScan();
  if (pending.length) note('Open Transfers to resume unfinished downloads.');
}

const sidebar = block('music-nav'),
  hero = block('music-hero'),
  bar = $('player'),
  coverButton = btn('♫', () => expand('cover'), 'cover-button');
document.querySelector('main').before(sidebar);
$('tools').before(hero);
const panel = block('now-panel'),
  sheet = block(
    'now-sheet',
    block(
      'row',
      btn('↓ Close', () => (sheet.hidden = true)),
      btn('Now playing', () => expand('cover')),
      btn('Lyrics', () => expand('lyrics')),
      btn('Up Next', () => expand('queue')),
      btn('Sleep', () => expand('sleep')),
      btn('Sound', soundSettings),
    ),
    panel,
  );
sheet.hidden = true;
document.body.append(sheet);
let mode = 'cover',
  sleepTimer,
  lyricStamps = {},
  syncLine = () => {};
const playPause = () => (media.paused ? media.play() : media.pause());
const togglePlay = btn('Play', playPause, 'primary play-toggle');
function openCaptions() {
  go('library');
  const videos = songs.filter((s) => s.video);
  const selection = el(
    'select',
    { ariaLabel: 'Local video' },
    ...videos.map((s) => el('option', { value: s.id }, s.title || s.name)),
  );
  modal(
    text('h2', 'Local subtitles'),
    text(
      'p',
      'Choose a library video to transcribe or translate into English. Processing stays on this device.',
    ),
    videos.length ? selection : text('small', 'Add a video to the library first.'),
    videos.length
      ? btn(
          'Open video controls',
          async () => {
            await play(selection.value);
            if (media.readyState < 1)
              await new Promise((resolve, reject) => {
                media.addEventListener('loadedmetadata', resolve, { once: true });
                setTimeout(() => reject(Error('Check the video format.')), 8000);
              });
            media.pause();
            watch.open();
          },
          'primary',
        )
      : btn(
          'Add video',
          () => {
            dialog.close();
            $('add').click();
          },
          'primary',
        ),
  );
}
const watch = watchTools({
  el,
  btn,
  text,
  block,
  modal,
  dialog,
  duration: (n) => duration(n) || '0:00',
  player: () => media,
  current: () => current,
  sourceFile: (id) => read('bodies', id),
});
bar.querySelector('.row').before(btn('Video controls', watch.open, 'watch-tools'));
attachControls(media);
bar.querySelector('.row').prepend(coverButton);
$('prev').after(togglePlay);
$('loop').after(
  btn('Lyrics', () => expand('lyrics'), 'bar-extra'),
  btn('Up Next', () => expand('queue'), 'bar-extra'),
);
$('playing').parentNode.onclick = () => expand('cover');
function libraryNav(list) {
  const active = ['library', 'lists'].includes(view);
  document.body.classList.toggle('music-view', active);
  sidebar.hidden = !active;
  hero.hidden = !active || (!list && view !== 'library');
  if (!active) return;
  const liked = () => {
    go('library');
    kind = 'favorites';
    render();
  };
  sidebar.replaceChildren(
    btn('All tracks', () => go('library')),
    btn('♥ Liked Songs', liked),
    ...[
      ['Recently played', 'lastPlayed'],
      ['Most played', 'plays'],
    ].map(([name, key]) =>
      btn(name, () => {
        go('library');
        kind = 'played';
        sort = key;
        render();
      }),
    ),
    btn('Browse playlists', () => go('lists')),
    integrated || native?.libraryRequest
      ? btn('Import Playlist', importSpotify, 'primary')
      : btn('Import playlist ZIP', () => go('lists')),
    ...lists.map((l) => btn('♫ ' + l.name, () => go('lists', l.id))),
  );
  const title =
    list?.name ||
    {
      favorites: 'Liked Songs',
      played: sort === 'plays' ? 'Most played' : 'Listening history',
      missing: 'Missing artwork',
      fresh: 'Never played',
      recentAdds: 'Added in 14 days',
      rediscover: 'Forgotten favorites',
    }[kind] ||
    'Your library';
  const first = filtered()[0];
  hero.replaceChildren(
    artwork(first),
    block(
      'stack',
      text('small', 'Cached on Device'),
      text('h2', title),
      block(
        'row',
        btn(
          'Play',
          () => {
            const ids = filtered().map((s) => s.id);
            if (ids.length) return play(ids[0], ids);
          },
          'primary',
        ),
        btn('Shuffle', shuffleLibrary),
        btn('Smart playlists', () =>
          modal(
            text('h2', 'Smart playlists'),
            ...Object.entries({
              recentAdds: 'Added in 14 days',
              rediscover: 'Favorites unheard for 30 days',
              fresh: 'Never played',
              played: 'Most played',
            }).map(([key, name]) =>
              btn(name, () => {
                dialog.close();
                go('library');
                kind = key;
                sort = key === 'played' ? 'plays' : 'recent';
                render();
              }),
            ),
          ),
        ),
        list?.missing?.length
          ? btn('Review missing · ' + list.missing.length, () => localImport(list))
          : null,
        integrated || native?.libraryRequest
          ? btn('Import Playlist', importSpotify, 'mobile-import')
          : null,
      ),
    ),
  );
}
function shuffleLibrary() {
  const ids = filtered().map((s) => s.id);
  for (let i = ids.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [ids[i], ids[j]] = [ids[j], ids[i]];
  }
  if (ids.length) return play(ids[0], ids);
}
function queueActions(song) {
  function add(next) {
    dialog.close();
    if (!current) return play(song.id, [song.id]);
    if (current === song.id) return;
    order = order.filter((id) => id !== song.id);
    order.splice(next ? order.indexOf(current) + 1 : order.length, 0, song.id);
    note(song.title + ' added to Up Next.');
  }
  modal(
    text('h2', song.title),
    btn('Play Next', () => add(true)),
    btn('Add to Queue', () => add(false)),
  );
}
function updatePlayer(song) {
  syncLine = () => {};
  if (!song) {
    if ('mediaSession' in navigator) navigator.mediaSession.metadata = null;
    return;
  }
  coverButton.replaceChildren(artwork(song));
  sheet.style.removeProperty('--cover');
  if (artFor(song)) {
    const img = new Image();
    img.onload = () => {
      if (current !== song.id) return;
      const c = document.createElement('canvas');
      c.width = c.height = 16;
      const ctx = c.getContext('2d');
      ctx.drawImage(img, 0, 0, 16, 16);
      const pixels = ctx.getImageData(0, 0, 16, 16).data,
        bins = new Map();
      for (let i = 0; i < pixels.length; i += 4) {
        const color = Array.from(pixels.slice(i, i + 3), (x) => Math.floor(x / 32) * 32).join(' ');
        bins.set(color, (bins.get(color) || 0) + 1);
      }
      sheet.style.setProperty('--cover', 'rgb(' + [...bins].sort((a, b) => b[1] - a[1])[0][0] + ')');
    };
    img.src = artFor(song);
  }
  if ('mediaSession' in navigator && window.MediaMetadata) {
    navigator.mediaSession.metadata = new MediaMetadata({
      title: song.title,
      artist: song.artist,
      album: song.album,
      artwork: artFor(song) ? [{ src: artFor(song) }] : [],
    });
    for (const [key, fn] of Object.entries({
      play: () => media.play(),
      pause: () => media.pause(),
      nexttrack: () => step(1),
      previoustrack: () => step(-1),
      seekto: (e) => (media.currentTime = e.seekTime),
    })) {
      try {
        navigator.mediaSession.setActionHandler(key, fn);
      } catch {}
    }
  }
  if (!sheet.hidden) expand(mode);
}
let startTouch;
sheet.ontouchstart = (e) => (startTouch = e.touches[0]);
sheet.ontouchend = (e) => {
  const p = e.changedTouches[0];
  if (!startTouch || mode !== 'cover') return;
  const dx = p.clientX - startTouch.clientX;
  if (Math.abs(dx) > 70 && Math.abs(dx) > Math.abs(p.clientY - startTouch.clientY) * 2)
    step(dx < 0 ? 1 : -1);
};
function expand(next) {
  const song = songById(current);
  if (!song) return;
  mode = next;
  sheet.hidden = false;
  syncLine = () => {};
  panel.replaceChildren();
  if (mode === 'lyrics') return lyricView(song).catch(fail);
  if (mode === 'cover') {
    panel.append(
      block(
        'now-cover',
        artwork(song),
        text('h2', song.title),
        text('p', song.artist),
        btn(song.favorite ? '♥ Liked' : '♡ Like', async () => {
          await saveTags(song, { favorite: !song.favorite });
        }),
      ),
    );
  } else if (mode === 'queue') {
    order = order.filter(songById);
    const first = order.indexOf(current) + 1;
    panel.append(text('h2', 'Up Next'));
    order.slice(first).forEach((id, n) => {
      const index = first + n;
      const move = (d) => {
        if (index + d < first || index + d >= order.length) return;
        order.splice(index + d, 0, ...order.splice(index, 1));
        expand(mode);
      };
      panel.append(
        block(
          'row',
          btn(songById(id).title, () => play(id), 'grow'),
          btn('↑', () => move(-1)),
          btn('↓', () => move(1)),
        ),
      );
    });
    if (first >= order.length) panel.append(text('p', 'Queue empty'));
  } else {
    panel.append(
      text('h2', 'Sleep timer'),
      ...[15, 30, 45, 60, 0].map((m) =>
        btn(m ? m + ' min' : 'Cancel timer', () => {
          clearTimeout(sleepTimer);
          if (m) sleepTimer = setTimeout(() => media.pause(), m * 60000);
          panel.replaceChildren(
            text('p', m ? 'Playback stops in ' + m + ' minutes.' : 'Timer cancelled.'),
          );
        }),
      ),
    );
  }
}
const pendingRequests = new Map();
window.libraryReply = (id, status, data) => {
  const callback = pendingRequests.get(id);
  if (callback) {
    pendingRequests.delete(id);
    callback(status, data);
  }
};
async function hub(path, body, method = 'POST') {
  if (native && body !== undefined) {
    if (!native.paired()) throw Error('Pair your Hub in Transfers first.');
    return new Promise((resolve, reject) => {
      const key = crypto.randomUUID();
      const timeout = setTimeout(() => {
        pendingRequests.delete(key);
        reject(Error('Hub timed out.'));
      }, 65000);
      pendingRequests.set(key, (status, raw) => {
        clearTimeout(timeout);
        try {
          const result = JSON.parse(raw);
          if (status >= 200 && status < 300) resolve(result);
          else
            reject(Error(typeof result.detail === 'string' ? result.detail : 'Check your paired Hub.'));
        } catch {
          reject(Error('Hub request failed.'));
        }
      });
      if (!native.libraryRequest(key, path, method, JSON.stringify(body)))
        window.libraryReply(key, 400, '{}');
    });
  }
  const form = body instanceof FormData;
  const res = await fetch(
    '/api/library/' + path,
    body === undefined
      ? {}
      : {
          method,
          headers: form ? {} : { 'Content-Type': 'application/json' },
          body: form ? body : JSON.stringify(body),
        },
  );
  const data = await res.json();
  if (!res.ok)
    throw Error(typeof data.detail === 'string' ? data.detail : 'Check the Hub connection and input.');
  return data;
}
async function pullLyrics(id, force = false) {
  const cached = await read('lyrics', id);
  if (!force && (!lyricStamps[id] || cached?.local || cached?.updatedAt >= lyricStamps[id])) return;
  const value = await hub('lyrics/' + id);
  if (
    cached?.updatedAt === value.updated_at ||
    (await read('lyrics', id))?.updatedAt !== cached?.updatedAt
  )
    return;
  await write([
    'lyrics',
    id,
    {
      trackId: id,
      lrc: value.lrc,
      offsetMs: value.offset_ms,
      source: value.source,
      updatedAt: value.updated_at,
    },
  ]);
  if (id === current && mode === 'lyrics' && !sheet.hidden) expand(mode);
}
function monitor(job, progress) {
  return new Promise((resolve, reject) => {
    const path = '/api/jobs/' + job.id;
    let stream;
    function update(state) {
      progress.textContent = state.message + ' · ' + state.progress + '%';
      if (['queued', 'running'].includes(state.status)) return false;
      stream?.close();
      if (state.status === 'done') resolve(state);
      else reject(Error(state.error || state.message));
      return true;
    }
    async function poll() {
      try {
        const r = await fetch(path);
        if (!r.ok) throw Error('Job unavailable.');
        if (!update(await r.json())) setTimeout(poll, 900);
      } catch (e) {
        reject(e);
      }
    }
    if (native || !window.EventSource || location.hostname === 'gpt-hub.invalid') return poll();
    stream = new EventSource(path + '/events');
    stream.onmessage = (e) => update(JSON.parse(e.data));
    stream.onerror = () => {
      stream.close();
      poll();
    };
  });
}

let revision = 0;
const checkedLyrics = new Set();
async function lyricView(song) {
  const version = ++revision,
    id = song.id;
  const record = (await read('lyrics', id)) || { lrc: '', offsetMs: 0, source: 'manual' };
  if (version !== revision || id !== current || mode !== 'lyrics') return;
  if (integrated && !record.local && !checkedLyrics.has(id)) {
    checkedLyrics.add(id);
    pullLyrics(id, true).catch(() => checkedLyrics.delete(id));
  }
  const status = text('small', ''),
    scroller = block('lyric-lines'),
    toolbar = block('row lyric-tools');
  const action = (fn) => async () => {
    try {
      await fn();
    } catch (e) {
      status.textContent = e.message;
    }
  };
  async function save(lrc, offsetMs, source = 'manual') {
    if (!lrc.trim() || lrc.length > 60000) throw Error('Choose lyrics up to 60,000 characters.');
    const local = { trackId: id, lrc, offsetMs, source, updatedAt: Date.now() / 1000, local: true };
    await write(['lyrics', id, local]);
    if (integrated || (native?.paired?.() && native?.libraryRequest)) {
      try {
        const row = await hub('lyrics/' + id, { lrc, offset_ms: offsetMs, source }, 'PUT');
        await write([
          'lyrics',
          id,
          (existing) =>
            existing?.updatedAt === local.updatedAt
              ? { ...local, local: false, updatedAt: row.updated_at }
              : existing,
        ]);
      } catch {
        note('Lyrics saved on this device.');
      }
    }
    if (current === id && mode === 'lyrics') expand(mode);
  }
  const upload = el('input', {
    type: 'file',
    accept: '.lrc,.srt',
    hidden: true,
    onchange: action(async () => {
      const f = upload.files[0];
      if (!f) return;
      if (f.size > 256000) throw Error('Lyrics file too large.');
      const parsed = parseLyrics(await f.text());
      await save(parsed.lrc, parsed.offsetMs);
    }),
  });
  const nudge = (d) =>
    save(record.lrc, Math.max(-10000, Math.min(10000, record.offsetMs + d)), record.source);
  toolbar.append(
    upload,
    btn('Import LRC / SRT', () => upload.click()),
    btn('Edit', () => {
      const editor = el('textarea', { rows: 12, value: record.lrc, maxLength: 60000 });
      panel.replaceChildren(
        editor,
        btn(
          'Save',
          action(() => save(parseLyrics(editor.value).lrc, record.offsetMs)),
        ),
        btn('Cancel', () => expand('lyrics')),
        status,
      );
    }),
    btn(
      '−0.25s',
      action(() => nudge(-250)),
    ),
    text('small', record.offsetMs / 1000 + 's'),
    btn(
      '+0.25s',
      action(() => nudge(250)),
    ),
  );
  if (integrated || (native?.paired?.() && native?.libraryRequest)) {
    if (record.lrc) {
      const target = el(
        'select',
        {},
        ...['English', 'Malay', 'Simplified Chinese', 'Japanese', 'Korean', 'Spanish'].map((t) =>
          el('option', { value: t }, t),
        ),
      );
      target.setAttribute('aria-label', 'Translate lyrics to');
      const translate = btn(
        'Translate',
        action(async () => {
          const primary = lines.filter((l) => !l.break);
          if (!primary.length) throw Error('Import timed lyrics first.');
          const lang = target.value;
          if (!confirm('Send these lines to your configured Hub AI for translation into ' + lang + '?'))
            return;
          translate.disabled = true;
          try {
            const additions = [];
            for (let i = 0; i < primary.length; i += 30) {
              status.textContent = 'Translating ' + (i + 1) + ' / ' + primary.length;
              const batch = primary.slice(i, i + 30);
              const translated = await hub('lyrics/translate', {
                target: lang,
                lines: batch.map((l) => l.parts[0]),
              });
              if (version !== revision) return;
              batch.forEach(({ at, parts }, j) => {
                const value = translated.lines[j];
                if (!parts.includes(value))
                  additions.push(
                    '[' +
                      String(Math.floor(at / 60000)).padStart(2, '0') +
                      ':' +
                      ((at % 60000) / 1000).toFixed(3).padStart(6, '0') +
                      ']' +
                      value,
                  );
              });
            }
            if (additions.length)
              await save(parseLyrics(record.lrc).lrc + '\n' + additions.join('\n'), record.offsetMs);
            else status.textContent = 'Already translated.';
          } finally {
            translate.disabled = false;
          }
        }),
      );
      toolbar.append(target, translate);
    }
    const isolate = el('input', { type: 'checkbox' });
    toolbar.append(
      btn(
        'Auto-fetch · LRCLIB',
        action(async () => {
          const data = await hub('lyrics/lookup', {
            track_name: song.title,
            artist_name: song.artist,
            duration: song.seconds,
          });
          if (!data.found) throw Error('Offline or no matching lyrics.');
          await save(data.synced_lyrics || data.plain_lyrics, 0, 'lrclib');
        }),
      ),
      el('label', {}, isolate, ' Isolate vocals'),
      btn(
        'Generate · Whisper',
        action(async () => {
          const form = new FormData();
          form.append('track_id', id);
          form.append('isolate_vocals', String(isolate.checked));
          if (!native) form.append('file', await read('bodies', id), 'audio.bin');
          await monitor(
            await hub(
              'lyrics/generate',
              native ? { track_id: id, isolate_vocals: isolate.checked } : form,
            ),
            status,
          );
          await pullLyrics(id, true);
        }),
      ),
    );
  }
  let last = -1,
    resumeTimer,
    paused = 0;
  const back = btn(
    'Back to current line',
    () => {
      paused = 0;
      last = -1;
      syncLine();
    },
    'back-line',
  );
  back.hidden = true;
  const { lines } = parseLyrics(record.lrc);
  panel.replaceChildren(toolbar, status, scroller, back);
  if (!lines.length) {
    scroller.append(text('pre', record.lrc || 'Import timed lyrics or add your own.'));
    return;
  }
  const nodes = lines.map((line) => {
    const b = btn(
      '',
      () => {
        media.currentTime = Math.max(0, (line.at + record.offsetMs) / 1000);
        paused = 0;
        last = -1;
        syncLine();
      },
      'lyric' + (line.break ? ' dots' : ''),
    );
    const words = line.words || [];
    b.append(
      ...(words.length ? words.map((w) => text('span', w.value)) : [line.parts[0]]),
      ...line.parts.slice(1).map((t) => text('small', t)),
    );
    return b;
  });
  scroller.append(...nodes);
  for (const event of ['wheel', 'touchmove', 'keydown'])
    scroller.addEventListener(
      event,
      () => {
        paused = Date.now() + 4000;
        clearTimeout(resumeTimer);
        resumeTimer = setTimeout(() => {
          if (version === revision && mode === 'lyrics') {
            paused = 0;
            syncLine();
          }
        }, 4000);
        back.hidden = false;
      },
      { passive: true },
    );
  syncLine = () => {
    if (sheet.hidden) return;
    const manual = Date.now() < paused;
    let lo = 0,
      hi = lines.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (lines[mid].at <= media.currentTime * 1000 - record.offsetMs) lo = mid + 1;
      else hi = mid;
    }
    const index = lo - 1;
    if (last !== index) nodes[last]?.querySelector('.word-now')?.classList.remove('word-now');
    if (lines[index]?.words) {
      const active = lines[index].words.findLastIndex(
        (w) => w.at <= media.currentTime * 1000 - record.offsetMs,
      );
      nodes[index]
        .querySelectorAll('span')
        .forEach((s, i) => s.classList.toggle('word-now', i === active));
    }
    if (index === last && (manual || back.hidden)) return;
    last = index;
    back.hidden = !manual;
    nodes.forEach((n, i) => {
      n.classList.toggle('past', i < index);
      n.classList.toggle('singing', i === index);
    });
    if (!manual) nodes[Math.max(0, index)].scrollIntoView({ behavior: 'smooth', block: 'center' });
  };
  syncLine();
}
let counted = false,
  audioContext,
  filters = [],
  deck = null,
  deckToken = 0;
const eqSources = new WeakSet();
const gainAt = (i) => Math.max(-9, Math.min(9, Number(localStorage.getItem('hub-band-' + i)) || 0));
function enableEQ(player = media) {
  if (!window.AudioContext) return;
  if (!audioContext) {
    audioContext = new AudioContext();
    let dest = audioContext.destination;
    for (const [i, f] of [90, 350, 1200, 4000, 11000].entries()) {
      const band = audioContext.createBiquadFilter();
      band.type = i === 0 ? 'lowshelf' : i === 4 ? 'highshelf' : 'peaking';
      band.frequency.value = f;
      band.gain.value = gainAt(i);
      band.connect(dest);
      dest = band;
      filters.push(band);
    }
  }
  if (!eqSources.has(player)) {
    audioContext.createMediaElementSource(player).connect(filters[4]);
    eqSources.add(player);
  }
  audioContext.resume().catch(fail);
}
function soundSettings() {
  const cross = el(
    'select',
    {
      onchange: (e) => {
        localStorage.setItem('hub-fade', e.target.value);
        clearDeck();
      },
    },
    ...[0, 2, 4, 6].map((n) =>
      el('option', { value: String(n) }, n ? n + ' seconds' : 'Off · preload next'),
    ),
  );
  cross.value = localStorage.getItem('hub-fade') || '0';
  const bands = [90, 350, 1200, 4000, 11000].map((f, i) => {
    const level = text('span', gainAt(i) + ' dB');
    const slider = el('input', {
      type: 'range',
      min: -9,
      max: 9,
      value: gainAt(i),
      oninput: () => {
        localStorage.setItem('hub-eq', 'on');
        enableEQ();
        localStorage.setItem('hub-band-' + i, slider.value);
        filters[i].gain.value = Number(slider.value);
        level.textContent = slider.value + ' dB';
      },
    });
    return el('label', { className: 'row' }, f + ' Hz', slider, level);
  });
  modal(
    text('h2', 'Sound'),
    el('label', {}, 'Crossfade ', cross),
    text('h3', 'Equalizer'),
    bands,
    btn('Reset equalizer', () => {
      filters.forEach((b) => (b.gain.value = 0));
      bands.forEach((_, i) => localStorage.removeItem('hub-band-' + i));
      localStorage.removeItem('hub-eq');
      soundSettings();
    }),
  );
}
function clearDeck() {
  deckToken++;
  if (!deck) return;
  media.volume = deck.volume;
  deck.node.pause();
  deck.node.removeAttribute('src');
  deck.node.load();
  URL.revokeObjectURL(deck.url);
  deck = null;
}
function nextId() {
  const ids = order.filter(songById),
    idx = ids.indexOf(current);
  return repeat === 'one' || idx < 0
    ? null
    : ids[idx + 1] || (repeat === 'all' && ids.length > 1 ? ids[0] : null);
}
function preload() {
  const left = media.duration - media.currentTime,
    id = nextId();
  if (deck && (deck.id !== id || left > 13)) clearDeck();
  if (!id || media.paused || !(left <= 12) || songById(current)?.video || songById(id)?.video) return;
  if (!deck) {
    const token = ++deckToken,
      node = el('video', { controls: true, playsInline: true, preload: 'auto' });
    deck = { id, node, volume: media.volume };
    read('bodies', id)
      .then((blob) => {
        if (token !== deckToken || !blob) return;
        node.src = deck.url = URL.createObjectURL(blob);
        if (audioContext) enableEQ(node);
      })
      .catch(() => clearDeck());
    return;
  }
  if (!deck.fading) deck.volume = media.volume;
  const fade = Math.min(
    Number(localStorage.getItem('hub-fade')) || 0,
    media.duration / 2,
    deck.node.duration / 2,
  );
  if (!(fade > 0 && left <= fade) || deck.node.readyState < 3) return;
  const incoming = deck.node;
  incoming.muted = media.muted;
  incoming.volume = deck.volume * (1 - left / fade);
  media.volume = (deck.volume * left) / fade;
  if (!deck.fading) {
    deck.fading = true;
    incoming.play().catch(() => {
      if (deck?.node === incoming) clearDeck();
    });
  }
}
function attachControls(node) {
  node.onplay = () => {
    if (node !== media) return;
    togglePlay.textContent = 'Pause';
    const song = songById(current);
    if (!song) return;
    native?.playback?.(song.title, song.artist, true);
    if (!counted) {
      counted = true;
      song.plays = (song.plays || 0) + 1;
      song.lastPlayed = Date.now();
      write([
        'songs',
        song.id,
        (s) => (s ? { ...s, plays: song.plays, lastPlayed: song.lastPlayed } : s),
      ]).catch(fail);
    }
  };
  node.onpause = () => {
    if (node !== media || !node.paused) return;
    remember();
    togglePlay.textContent = 'Play';
    if (!node.ended) {
      if (deck?.fading) clearDeck();
      const song = songById(current);
      if (song) native?.playback?.(song.title, song.artist, false);
    }
  };
  node.onseeking = () => {
    if (node === media && deck?.fading) clearDeck();
  };
  node.ontimeupdate = () => {
    if (node === media) {
      if (songById(current)?.video) watch.tick();
      syncLine();
      preload();
    }
  };
  node.onended = () => {
    if (node !== media) return;
    remember();
    if (!deck || nextId() !== deck.id || !deck.url || deck.node.readyState < 2) {
      clearDeck();
      native?.playback?.('', '', false);
      step(1, true);
      return;
    }
    const next = deck;
    deck = null;
    deckToken++;
    ticket++;
    node.replaceWith(next.node);
    node.removeAttribute('src');
    node.load();
    URL.revokeObjectURL(url);
    media = next.node;
    media.id = 'media';
    media.volume = next.volume;
    media.muted = node.muted;
    current = next.id;
    url = next.url;
    counted = false;
    labelPlayer();
    attachControls(media);
    if (media.paused) media.play().catch(fail);
    else media.onplay();
  };
}
window.playerCommand = (cmd) => {
  if (cmd === 'next') step(1);
  else if (cmd === 'previous') step(-1);
  else if (cmd === 'pause') media.pause();
  else if (cmd === 'play') media.play().catch(fail);
};
start().catch(fail);

import { matcher, playlistId, parseExport } from './local-playlists.js';
function localImport(list) {
  const url = el('input', { type: 'url', placeholder: 'https://open.spotify.com/playlist/…' });
  const csv = el('input', { type: 'file', accept: '.csv,text/csv' });
  const status = text('small', '');
  function review(name, tracks) {
    const match = matcher(songs);
    const rows = tracks.map((track) => ({ track, id: match(track), include: true }));
    const content = block('stack'),
      summary = text('small', '');
    const title = el('input', { value: name.slice(0, 70), maxLength: 70, readOnly: !!list });
    let offset = 0;
    function paint() {
      const missing = rows.filter((r) => r.include && !r.id).length;
      summary.textContent =
        rows.filter((r) => r.include && r.id).length +
        ' matched · ' +
        missing +
        ' missing · ' +
        (offset + 1) +
        '–' +
        Math.min(offset + 10, rows.length) +
        ' of ' +
        rows.length;
      content.replaceChildren(
        ...rows.slice(offset, offset + 10).map((r) => {
          const check = el('input', { type: 'checkbox', checked: r.include });
          check.onchange = () => {
            r.include = check.checked;
            paint();
          };
          const pick = el('input', { type: 'search', placeholder: 'Find a local song', hidden: true }),
            results = block('stack');
          pick.oninput = () => {
            results.replaceChildren(
              ...songs
                .filter((s) => !s.video && matches(s, pick.value.toLowerCase()))
                .slice(0, 8)
                .map((s) =>
                  btn(s.title + ' · ' + s.artist, () => {
                    r.id = s.id;
                    paint();
                  }),
                ),
            );
          };
          return block(
            'stack',
            el('label', {}, check, r.track.title + ' · ' + r.track.artist),
            btn(r.id ? 'Matched · ' + songById(r.id).title : 'Missing · Choose local file', () => {
              pick.hidden = false;
              pick.focus();
              pick.oninput();
            }),
            pick,
            results,
          );
        }),
      );
    }
    paint();
    modal(
      text('h2', 'Match Preview'),
      title,
      summary,
      block(
        'row',
        btn('Previous', () => {
          offset = Math.max(0, offset - 10);
          paint();
        }),
        btn('Next 10', () => {
          if (offset + 10 < rows.length) offset += 10;
          paint();
        }),
      ),
      text('small', 'Checked missing tracks stay in this playlist for later review.'),
      btn(
        'Save playlist',
        async () => {
          const name = title.value.trim();
          if (
            !name ||
            lists.some((l) => l.id !== list?.id && l.name.toLowerCase() === name.toLowerCase())
          )
            throw Error('Choose a unique playlist name.');
          const id = list?.id || randomId(),
            ids = [
              ...new Set([
                ...(list?.ids || []),
                ...rows.filter((r) => r.include && r.id).map((r) => r.id),
              ]),
            ];
          const missing = rows.filter((r) => r.include && !r.id).map((r) => r.track);
          if (!list && !ids.length && !missing.length) throw Error('Select tracks first.');
          await write(['lists', id, { ...list, id, name, ids, missing }]);
          dialog.close();
          await refresh();
          go('lists', id);
        },
        'primary',
      ),
      content,
    );
  }
  if (list) return review(list.name, list.missing);
  modal(
    text('h2', 'Import Playlist'),
    text(
      'p',
      'Match music on this phone. Public previews can be partial. Use CSV for a complete offline list.',
    ),
    url,
    el('label', {}, 'Or use an Exportify CSV', csv),
    btn(
      'Match Preview',
      async () => {
        try {
          const file = csv.files[0];
          if (file) {
            if (file.size > 4000000) throw Error('Choose a CSV under 4 MB.');
            return review(file.name.replace(/\.csv$/i, ''), parseExport(await file.text()));
          }
          const id = playlistId(url.value);
          status.textContent = 'Reading playlist…';
          const response = await fetch('/spotify/' + id);
          if (!response.ok) throw Error('Preview unavailable. Use an Exportify CSV.');
          const data = await response.json();
          if (!data.tracks.length) throw Error('No public tracks. Try CSV.');
          if (status.isConnected) review(data.name, data.tracks);
        } catch (e) {
          status.textContent = e.message;
        }
      },
      'primary',
    ),
    status,
    native?.paired?.() ? btn('Use paired Hub', () => importSpotify(true)) : null,
  );
}
function importSpotify(paired = false) {
  if (native && paired !== true) return localImport();
  const url = el('input', { type: 'url', placeholder: 'https://open.spotify.com/playlist/…' });
  const csv = el('input', { type: 'file', accept: '.csv,text/csv', hidden: true });
  const audio = el('input', {
    type: 'file',
    accept: '.mp3,.m4a,.wav,.flac,.ogg,.opus,.aac',
    multiple: true,
  });
  const result = block('stack'),
    status = text('small', '');
  const cover = el('input', { type: 'file', accept: 'image/jpeg,image/png' });
  const description = el('label', {}, 'Match audio files from your device (optional)', audio);
  const endpoint = 'import/spotify/';
  const tabs = block(
    'row',
    btn('Spotify URL', () => switchTab(false)),
    btn('Upload CSV (Exportify)', () => switchTab(true)),
  );
  function switchTab(useCSV) {
    url.hidden = useCSV;
    csv.hidden = !useCSV;
    result.replaceChildren();
    status.textContent = '';
    for (const [i, b] of [...tabs.children].entries())
      b.setAttribute('aria-pressed', String(i === Number(useCSV)));
  }
  switchTab(false);
  const describeSong = (s) => ({
    title: s.title,
    artist: s.artist || '',
    album: s.album || '',
    duration_sec: s.seconds || 0,
  });
  async function preview(button) {
    button.disabled = true;
    try {
      result.replaceChildren();
      status.textContent = 'Matching library…';
      const files = [...audio.files],
        candidates = [];
      if (files.length > 199) throw Error('Choose up to 199 audio files.');
      for (const f of files) candidates.push(describeSong(await describe(f, f.name)));
      const options = {
        library: songs.filter((s) => !s.video).map((s) => ({ ...describeSong(s), track_id: s.id })),
        candidates,
      };
      let data;
      if (csv.hidden) data = await hub(endpoint + 'preview', { ...options, url: url.value.trim() });
      else {
        if (!csv.files[0]) throw Error('Choose a CSV first.');
        const form = new FormData();
        form.append('file', csv.files[0]);
        form.append('options', JSON.stringify(options));
        if (csv.files[0].size > 4 * 1024 ** 2) throw Error('Choose a CSV up to 4 MiB.');
        data = await hub(
          endpoint + 'preview',
          native ? { ...options, csv_text: await csv.files[0].text() } : form,
        );
      }
      status.textContent = data.notice || '';
      const name = el('input', { value: data.name, maxLength: 120 });
      const auto = el('input', { type: 'checkbox', checked: true });
      const rows = data.tracks.map((s) => {
        const check = el('input', { type: 'checkbox', checked: !!s.track_id || s.upload != null });
        const pill = text('small', '');
        pill.className = 'match-pill';
        const file = el(
          'select',
          { ariaLabel: 'Audio for ' + s.title },
          el('option', { value: '' }, 'Choose a local file'),
          ...files.map((f, i) => el('option', { value: String(i) }, f.name)),
        );
        file.value = s.upload == null ? '' : String(s.upload);
        function update() {
          check.disabled = !s.track_id && !file.value;
          check.checked = !check.disabled;
          pill.textContent = s.track_id
            ? 'Already in Library'
            : file.value
              ? 'Will Fetch · local file'
              : 'Skip';
        }
        file.onchange = update;
        update();
        const node = block(
          'match-row',
          el('label', {}, check, ' ' + s.title + ' · ' + s.artist),
          pill,
          s.track_id || native ? null : file,
        );
        return { node, check, file, s };
      });
      const run = btn(
        'Import Playlist',
        async (b) => {
          const chosen = rows.filter((r) => r.check.checked && !r.check.disabled);
          if (!chosen.length) throw Error('Choose matches or provide audio files.');
          const form = new FormData();
          if (cover.files[0]) form.append('cover', cover.files[0]);
          let index = 0;
          const tracks = chosen.map(({ s, file }) => {
            if (s.track_id) return s;
            form.append('files', files[Number(file.value)]);
            return { ...s, upload: index++ };
          });
          form.append(
            'playlist',
            JSON.stringify({ name: name.value, tracks, fetch_lyrics: auto.checked }),
          );
          b.disabled = true;
          try {
            status.textContent = 'Saving playlist…';
            const job = await monitor(
              await hub(endpoint + 'run', native ? JSON.parse(form.get('playlist')) : form),
              status,
            );
            const list = job.data.playlist;
            if (job.files.length) {
              await connect();
              const incoming = history.filter((r) => r.job === job.id && !songById(r.sha256));
              if (incoming.length) await runQueue(incoming.map((r) => ({ ...r, offset: 0 })));
            }
            for (const id of list.ids)
              if (auto.checked && !(await read('lyrics', id))?.local)
                await pullLyrics(id, true).catch(() => {});
            const id = 'shared-' + list.id;
            await write(['lists', id, { id, name: list.name, ids: list.ids }]);
            await refresh();
            dialog.close();
            go('lists', id);
          } finally {
            b.disabled = false;
          }
        },
        'primary',
      );
      result.append(
        text('h3', 'Match preview · ' + rows.length),
        name,
        el('label', {}, auto, ' Look up missing lyrics on LRCLIB'),
        block(
          'row',
          btn('Select all matches', () => rows.forEach((r) => (r.check.checked = !r.check.disabled))),
          run,
        ),
        block('match-preview', ...rows.map((r) => r.node)),
      );
    } catch (e) {
      status.textContent = e.message;
    } finally {
      button.disabled = false;
    }
  }
  modal(
    text('h2', 'Import Playlist'),
    tabs,
    url,
    csv,
    native
      ? text('p', 'Pair in Transfers and add files to your library before matching.')
      : block(
          'stack',
          description,
          el('label', {}, 'Cover for new files (optional JPEG or PNG)', cover),
        ),
    text(
      'small',
      'Only add audio you have permission to download. Spotify supplies playlist metadata. Selected audio is sent to this Hub for tagging.',
    ),
    btn('Match Preview', preview),
    status,
    result,
  );
}
