import { Zip, ZipDeflate } from 'fflate';

export const normalize = (value) => value.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase();
export function matches(song, query) {
  const haystack = normalize([song.title, song.name, song.artist, song.album].join(' '));
  return normalize(query)
    .split(/\s+/)
    .every((word) => haystack.includes(word));
}

export function cleanName(value) {
  return (
    Array.from(value.replace(/[^\p{L}\p{N} _.-]/gu, '_').trim())
      .slice(0, 55)
      .join('')
      .replace(/^[. ]+|[. ]+$/g, '') || 'Playlist'
  );
}

const utf8 = new TextEncoder();
const maxIndex = 8 * 1024 * 1024;
let saving = false;

// Send only bounded chunks across the Android bridge. The picker owns the
// temporary output once finishExport succeeds.
async function save(name, produce) {
  if (saving) throw Error('Another export is in progress.');
  const native = window.HubMedia;
  const parts = [];
  if (native && !native.startExport(name))
    throw Error('Cannot start export. Finish the current save first.');
  saving = true;
  try {
    await produce((bytes) => {
      if (!native) {
        parts.push(new Blob([bytes]));
        return;
      }
      for (let i = 0; i < bytes.length; i += 24576)
        if (!native.appendExport(btoa(String.fromCharCode(...bytes.subarray(i, i + 24576)))))
          throw Error('Cannot write export. Check free space.');
    });
    if (native) {
      if (!native.finishExport()) throw Error('Cannot open Save As.');
    } else {
      const url = URL.createObjectURL(new Blob(parts, { type: 'application/octet-stream' }));
      Object.assign(document.createElement('a'), { href: url, download: name }).click();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    }
  } catch (error) {
    native?.cancelExport();
    throw error;
  } finally {
    saving = false;
  }
}

export function indexFile(name, body) {
  const bytes = utf8.encode(body);
  if (bytes.length > maxIndex) throw Error('Playlist exceeds 8 MB. Export smaller groups.');
  return save(name, (write) => write(bytes));
}

export function saveProfile(profile) {
  return indexFile('Hub-profile.json', JSON.stringify(profile));
}

export function backup(lists) {
  if (lists.length > 2000) throw Error('Back up at most 2,000 playlists.');
  return indexFile(
    'Hub-playlists.json',
    JSON.stringify({
      format: 'hub-playlists-v1',
      lists: lists.map(({ name, ids, folder, missing }) => ({ name, ids, folder, missing })),
    }),
  );
}

function m3u(rows, paths, playlist) {
  const lines = ['#EXTM3U'];
  if (playlist) lines.push('#HUB-LIST:' + JSON.stringify(playlist));
  rows.forEach((song, i) => {
    const title = [song.artist, song.title]
      .filter(Boolean)
      .join(' - ')
      .replace(/[\r\n]/g, ' ');
    lines.push(
      '#EXTINF:' + (Math.round(song.seconds) || -1) + ',' + title,
      ...(playlist
        ? [
            '#HUB-TAGS:' +
              JSON.stringify({
                title: song.title.slice(0, 1024),
                artist: song.artist.slice(0, 1024),
                album: song.album.slice(0, 1024),
                favorite: !!song.favorite,
              }),
          ]
        : []),
      '#HUB-ID:' + song.id,
      './' + paths[i].replace(/[\r\n]/g, '_'),
    );
  });
  return lines.join('\n') + '\n';
}

export function exportList(name, rows) {
  return indexFile(
    'Hub-' + cleanName(name) + '.m3u8',
    m3u(
      rows,
      rows.map((s) => s.name),
    ),
  );
}

export async function exportZip(name, rows, read, progress, signal) {
  if (
    !rows.length ||
    rows.length > 199 ||
    rows.reduce((total, s) => total + s.size, 0) > 512 * 1024 * 1024
  )
    throw Error('Select up to 199 files totaling at most 512 MB.');
  const paths = rows.map(
    (s, i) =>
      String(i + 1).padStart(3, '0') +
      ' - ' +
      cleanName(s.name.replace(/\.[^.]+$/, '')) +
      s.name.slice(s.name.lastIndexOf('.')),
  );
  // DocumentFiles uses ZipInputStream. It needs DEFLATED entries for streamed
  // sizes, with room for the playlist within its 200-entry and 512 MiB limits.
  const sidecars = await Promise.all(
    rows.map(async (s) => {
      const cached = await read('lyrics', s.id);
      return cached?.lrc ? utf8.encode('[offset:' + cached.offsetMs + ']\n' + cached.lrc) : null;
    }),
  );
  if (rows.length + sidecars.filter(Boolean).length > 199)
    throw Error('Include fewer tracks to leave space for lyrics.');
  const index = utf8.encode(m3u(rows, paths, name));
  if (index.length > maxIndex) throw Error('Playlist details exceed 8 MB. Export smaller groups.');
  if (
    rows.reduce(
      (sum, s) => sum + s.size,
      index.length + sidecars.reduce((sum, b) => sum + (b?.length || 0), 0),
    ) >
    512 * 1024 * 1024
  )
    throw Error('Leave room for the playlist within 512 MB.');
  await save('Hub-' + cleanName(name) + '.zip', async (write) => {
    const zip = new Zip((error, data) => {
      if (error) throw error;
      write(data);
    });
    const list = new ZipDeflate('Playlist.m3u8');
    zip.add(list);
    list.push(index, true);
    for (const [i, song] of rows.entries()) {
      progress('Packing ' + (i + 1) + ' of ' + rows.length + ' · ' + song.name);
      const blob = await read('bodies', song.id);
      if (!blob || blob.size !== song.size) throw Error('Missing offline copy of ' + song.name);
      if (sidecars[i]) {
        const lyrics = new ZipDeflate(paths[i].replace(/\.[^.]+$/, '.lrc'));
        zip.add(lyrics);
        lyrics.push(sidecars[i], true);
      }
      const file = new ZipDeflate(paths[i], { level: 0 });
      zip.add(file);
      for (let offset = 0; offset < blob.size; offset += 524288) {
        const end = Math.min(blob.size, offset + 524288);
        const chunk = new Uint8Array(await blob.slice(offset, end).arrayBuffer());
        if (signal.aborted) throw Error('Export cancelled.');
        file.push(chunk, end === blob.size);
      }
    }
    zip.end();
  });
}

// Match Hub files by content ID. External M3U paths are labels only and
// never grant filesystem access or trigger a network request.
export async function previewImport(file, songs) {
  if (file.size > maxIndex || !/\.(json|m3u8?)$/i.test(file.name))
    throw Error('Choose a Hub JSON or UTF-8 M3U playlist up to 8 MB.');
  const source = await file.text();
  const known = new Set(songs.map((s) => s.id));
  let lists,
    skipped = 0;
  if (/\.json$/i.test(file.name)) {
    const data = JSON.parse(source);
    if (data?.format !== 'hub-playlists-v1' || !Array.isArray(data.lists))
      throw Error('Choose a Hub playlist backup.');
    if (data.lists.length > 2000) throw Error('Import at most 2,000 playlists at once.');
    lists = data.lists;
  } else {
    const files = new Map(),
      ids = [];
    for (const song of songs) {
      const key = song.name.toLowerCase();
      files.set(key, files.has(key) ? null : song.id);
    }
    let hash = null;
    for (const raw of source.split(/\r\n?|\n/)) {
      const line = raw.trim();
      if (line.startsWith('#HUB-ID:')) hash = line.slice(8);
      if (!line || line.startsWith('#')) continue;
      const remote = /^[a-z][a-z0-9+.-]*:\/\//i.test(line);
      const value = hash || files.get(line.split(/[\\/]/).pop().toLowerCase());
      if (!remote && value) ids.push(value);
      else skipped++;
      hash = null;
    }
    lists = [{ name: file.name.replace(/\.m3u8?$/i, '').replace(/^Hub-/, '') || 'Playlist', ids }];
  }
  const ready = [];
  for (const list of lists) {
    if (typeof list?.name !== 'string' || !list.name.trim() || !Array.isArray(list.ids))
      throw Error('Invalid playlist backup.');
    const ids = [...new Set(list.ids.filter((id) => known.has(id)))];
    skipped += list.ids.length - ids.length;
    const folder =
      typeof list.folder === 'string' && list.folder !== '*' ? list.folder.trim().slice(0, 50) : '';
    const missing = Array.isArray(list.missing)
      ? list.missing
          .slice(0, 3000)
          .filter((t) => typeof t?.title === 'string' && typeof t.artist === 'string')
          .map((t) => ({
            title: t.title.slice(0, 300),
            artist: t.artist.slice(0, 300),
            album: typeof t.album === 'string' ? t.album.slice(0, 300) : '',
            seconds: Number.isFinite(t.seconds) && t.seconds > 0 ? t.seconds : 0,
          }))
      : [];
    if (ids.length || missing.length || (!list.ids.length && /\.json$/i.test(file.name)))
      ready.push({
        name: list.name.trim().slice(0, 70),
        ids,
        ...(folder ? { folder } : {}),
        ...(missing.length ? { missing } : {}),
      });
  }
  return { ready, skipped };
}
