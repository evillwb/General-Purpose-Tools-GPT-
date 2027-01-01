export function playlistId(value) {
  const match =
    /^https:\/\/open\.spotify\.com\/playlist\/([a-zA-Z0-9]{22})(?:\?[a-zA-Z0-9_=&%-]+)?$/.exec(
      value.trim(),
    );
  if (!match) throw Error('Paste a public open.spotify.com playlist link.');
  return match[1];
}
export function parseExport(input) {
  if (input.length > 4000000) throw Error('CSV is too large.');
  const data = input.replace(/^\uFEFF/, '');
  let field = '',
    row = [],
    quoted = false,
    header;
  const tracks = [];
  for (let i = 0; i <= data.length; i++) {
    const c = data[i] ?? '\n';
    if (c === '"') {
      if (quoted && data[i + 1] === '"') {
        field += '"';
        i++;
      } else quoted = !quoted;
    } else if (!quoted && (c === ',' || c === '\n')) {
      row.push(field.trim());
      field = '';
      if (row.length > 150) throw Error('Too many columns.');
      if (c === ',') continue;
      if (!header) {
        header = row;
        if (!header.includes('Track Name') || !header.includes('Artist Name(s)'))
          throw Error('Choose an Exportify CSV with Track Name and Artist Name(s).');
      } else {
        const get = (k) => (row[header.indexOf(k)] || '').slice(0, 300);
        if (get('Track Name'))
          tracks.push({
            title: get('Track Name'),
            artist: get('Artist Name(s)'),
            album: get('Album Name'),
            seconds: Number(get('Duration (ms)')) / 1000 || 0,
          });
        if (tracks.length > 3000) throw Error('Import up to 3,000 tracks at a time.');
      }
      row = [];
    } else field += c;
  }
  if (quoted || !tracks.length) throw Error('Invalid or empty CSV.');
  return tracks;
}
const normalize = (value) =>
  (value || '')
    .normalize('NFKD')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]/gu, '');
export function matcher(songs) {
  const index = new Map();
  const key = (s) => normalize(s.artist) + '/' + normalize(s.title);
  for (const song of songs) {
    if (song.video || !normalize(song.artist) || !normalize(song.title)) continue;
    const k = key(song);
    if (!index.has(k)) index.set(k, []);
    index.get(k).push(song);
  }
  return (track) => {
    const delta = (s) => (s.seconds && track.seconds ? Math.abs(s.seconds - track.seconds) : 5);
    const hits = (index.get(key(track)) || [])
      .filter((s) => delta(s) <= 5)
      .sort((a, b) => delta(a) - delta(b));
    return hits.length > 1 && delta(hits[0]) === delta(hits[1]) ? null : hits[0]?.id;
  };
}
