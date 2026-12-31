import { openPlaylistZip } from './playlist-zip.js';
import { normalize, matches, exportList, exportZip, previewImport, backup } from './library-files.js';
import { scans } from './scans.js';
import { office } from './office.js';
import { dashboard } from './dashboard.js';
import { creative } from './creative.js';
import { documents } from './documents.js';
import { editor } from './editor.js';
import { downloader } from './downloads.js';
import { parseBlob } from 'music-metadata';
import { sha256 } from '@noble/hashes/sha256';
import { ID3Writer } from 'browser-id3-writer';

const $ = (id) => document.getElementById(id),
  native = window.HubMedia;
const integrated = location.pathname === '/media.html';
const report = (message) => {
  if (integrated) parent.postMessage({ action: 'media', message }, location.origin);
  else window.chrome?.webview?.postMessage(message);
};
const media = $('media'),
  dialog = document.querySelector('dialog');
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
    const req = indexedDB.open('gpt-hub-media', 1);
    req.onupgradeneeded = () => {
      for (const name of ['songs', 'bodies', 'lists', 'queue', 'parts'])
        req.result.createObjectStore(name);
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
async function refresh() {
  [songs, lists] = await Promise.all([read('songs'), read('lists')]);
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
    changes.push(['songs', id, song], ['bodies', id, file.slice(0, file.size, file.type)]);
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
        await write(['lists', id, { id, name, ids: list?.ids || group || (first ? [first] : []) }]);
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
            'Remove this library copy and all its playlist entries? Your original file stays in place.',
          )
        )
          return;
        if (current === song.id) stop();
        await write(
          ['songs', song.id],
          ['bodies', song.id],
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
  const request = ticket,
    body = await read('bodies', id);
  if (!body || ticket !== request) return;
  current = id;
  labelPlayer();
  $('player').hidden = false;
  $('player').classList.toggle('video', songById(id).video);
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
  if (!ids.length || (auto && idx >= ids.length)) return;
  play(ids[(idx + ids.length) % ids.length]).catch(fail);
}
$('close').onclick = stop;
$('prev').onclick = () => step(-1);
$('next').onclick = () => step(1);
$('loop').onclick = () => {
  $('loop').setAttribute('aria-pressed', String((media.loop = !media.loop)));
};
media.onended = () => {
  remember();
  step(1, true);
};
media.onpause = remember;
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
const direct = downloader({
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
      direct,
      modal,
    })
  : null;
let requested = '';
if (home)
  window.hubBack = () => {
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
            changes.push(['songs', row.id, song], ['bodies', row.id, body]);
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
  const additions = ready.map(({ name, ids }) => {
    return { id: randomId(), name: uniqueName(name, names), ids };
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
  if (lists.length) tools.append(field);
  function draw() {
    const rows = [];
    for (const l of lists.slice().sort((a, b) => a.name.localeCompare(b.name))) {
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
        (kind === 'favorites'
          ? s.favorite
          : kind === 'unlisted'
            ? !assigned.has(s.id)
            : s.video === (kind === 'video'))) &&
      (!search || matches(s, search)),
  );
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
  return s?.art
    ? el('img', { className: 'art', alt: '', src: s.art, loading: 'lazy' })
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
      s.favorite ? '★' : '☆',
      async () => {
        await write(['songs', s.id, { ...s, favorite: !s.favorite }]);
        songs = await read('songs');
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
      btn('Shuffle', () => {
        const ids = filtered().map((x) => x.id);
        for (let i = ids.length - 1; i > 0; i--) {
          const j = Math.floor(Math.random() * (i + 1));
          [ids[i], ids[j]] = [ids[j], ids[i]];
        }
        if (ids.length) return play(ids[0], ids);
      }),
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
        text('strong', list.name + ' · ' + missing.length + ' new files available'),
        btn('Import playlist', async () => {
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
start().catch(fail);
