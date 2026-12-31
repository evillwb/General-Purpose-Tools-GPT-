import {
  BlobReader,
  ZipReader,
  WARNING_MISMATCHED_LOCAL_FILE_HEADER_BIT_FLAG,
} from '@zip.js/zip.js/lib/zip-core-native.js';
import { sha256 } from '@noble/hashes/sha256';

const MiB = 1048576;
const invalid = 'Choose an intact Hub playlist ZIP created with Save ZIP.';
function requireValid(ok) {
  if (!ok) throw Error(invalid);
}

// Hub exports have a small directory and flat, numbered media filenames.
// Bound directory reads as well as the actual bytes delivered by the inflater.
class PlaylistReader extends BlobReader {
  readUint8Array(offset, length) {
    requireValid(length <= 2 * MiB);
    return super.readUint8Array(offset, length);
  }
}

async function extract(entry, expected, type, signal, progress) {
  const chunks = [];
  const hash = sha256.create();
  let size = 0;
  await entry.getData(
    new WritableStream({
      write(bytes) {
        signal.throwIfAborted();
        size += bytes.length;
        requireValid(size <= entry.uncompressedSize);
        hash.update(bytes);
        chunks.push(new Blob([bytes]));
        progress?.(size);
      },
    }),
    { signal, strictness: 'tolerant' },
  );
  // fflate streams files with the data-descriptor bit set only in the local
  // header. Accept that one difference for existing and new Hub exports.
  requireValid(
    entry.warnings.every(
      (w) =>
        w.reason === WARNING_MISMATCHED_LOCAL_FILE_HEADER_BIT_FLAG &&
        entry.localDirectory.rawBitFlag === (entry.rawBitFlag | 8),
    ),
  );
  requireValid(size === entry.uncompressedSize);
  if (expected) {
    const actual = Array.from(hash.digest(), (n) => n.toString(16).padStart(2, '0')).join('');
    if (actual !== expected) throw Error('File contents do not match the playlist. Export a fresh ZIP.');
  }
  return new Blob(chunks, { type });
}

function tagsFor(line) {
  const tags = JSON.parse(line);
  requireValid(
    tags &&
      ['title', 'artist', 'album'].every((k) => typeof tags[k] === 'string' && tags[k].length <= 1024),
  );
  return { title: tags.title, artist: tags.artist, album: tags.album, favorite: tags.favorite === true };
}

export async function openPlaylistZip(file, supported, signal) {
  requireValid(file.size <= 514 * MiB);
  const zip = new ZipReader(new PlaylistReader(file), {
    useWebWorkers: false,
    strictness: 'strict',
    filenameValidation: 'strict',
    checkCrc32: true,
    checkOverlappingEntry: true,
  });
  try {
    const entries = new Map();
    let total = 0;
    for await (const entry of zip.getEntriesGenerator()) {
      signal.throwIfAborted();
      total += entry.uncompressedSize;
      requireValid(
        entries.size < 200 &&
          total <= 512 * MiB &&
          entry.uncompressedSize > 0 &&
          !entry.directory &&
          !entry.encrypted &&
          [0, 8].includes(entry.compressionMethod) &&
          !/[\\/:\x00-\x1f]/.test(entry.filename) &&
          !entries.has(entry.filename),
      );
      entries.set(entry.filename, entry);
    }
    const index = entries.get('Playlist.m3u8');
    requireValid(index && index.uncompressedSize <= 8 * MiB && entries.size > 1);
    entries.delete(index.filename);
    const source = await (await extract(index, null, 'text/plain', signal)).text();
    const lines = source.trimEnd().split(/\r?\n/, 802);
    requireValid(lines.length < 802 && lines.shift() === '#EXTM3U');
    let name = file.name.replace(/\.zip$/i, '').replace(/^Hub-/, '');
    if (lines[0]?.startsWith('#HUB-LIST:')) name = JSON.parse(lines.shift().slice(10));
    requireValid(typeof name === 'string' && name.trim().length > 0);
    const rows = [],
      seen = new Set();
    while (lines.length) {
      requireValid(lines.shift().startsWith('#EXTINF:'));
      const tags = lines[0]?.startsWith('#HUB-TAGS:') ? tagsFor(lines.shift().slice(10)) : null;
      const id = /^#HUB-ID:([a-f0-9]{64})$/.exec(lines.shift())?.[1];
      const path = lines.shift();
      requireValid(id && !seen.has(id) && path?.startsWith('./'));
      const entry = entries.get(path.slice(2));
      requireValid(
        entry && /^\d{3} - .+\.[a-zA-Z0-9]+$/.test(entry.filename) && supported.test(entry.filename),
      );
      entries.delete(entry.filename);
      const side = entries.get(entry.filename.replace(/\.[^.]+$/, '.lrc'));
      if (side) {
        requireValid(side.uncompressedSize <= 256000);
        entries.delete(side.filename);
      }
      seen.add(id);
      rows.push({
        id,
        tags,
        lyrics: side ? async () => (await extract(side, null, 'text/plain', signal)).text() : null,
        name: entry.filename.slice(6),
        size: entry.uncompressedSize,
        read: (type, progress) => extract(entry, id, type, signal, progress),
      });
    }
    requireValid(!entries.size && rows.length);
    return { name: name.trim().slice(0, 70), rows, close: () => zip.close() };
  } catch {
    await zip.close();
    throw Error(invalid);
  }
}
