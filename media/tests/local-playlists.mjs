import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
async function source(name) {
  const code = await readFile(new URL('../web/' + name + '.js', import.meta.url));
  return import('data:text/javascript;base64,' + code.toString('base64'));
}
const { parseExport, playlistId, matcher } = await source('local-playlists');
const { parseLyrics } = await source('lyrics');
const link = 'https://open.spotify.com/playlist/' + 'A'.repeat(22);
assert.equal(playlistId(link + '?si=test'), 'A'.repeat(22));
for (const bad of [
  link + '/',
  link + 'a',
  link.replace('.com', '.com.example'),
  link.replace('https', 'http'),
])
  assert.throws(() => playlistId(bad));
const [track] = parseExport(
  '\uFEFFTrack Name,Artist Name(s),Album Name,Duration (ms)\r\n"Test, ""One""",Ártist,Room,105000\r\n',
);
assert.equal(track.title, 'Test, "One"');
const song = { id: '1', artist: 'artist', title: 'test one', seconds: 103 };
assert.equal(matcher([song])(track), '1');
assert.equal(matcher([{ ...song, seconds: 95 }])(track), undefined);
assert.equal(matcher([song, { ...song, id: '2' }])(track), null);
assert.throws(() => parseExport('Track Name,Artist Name(s)\n"bad,artist'));
const [line] = parseLyrics('[00:01.00]<00:01.00>First <00:01.50>second\n[00:01.00]Translation').lines;
assert.deepEqual(line.parts, ['First second', 'Translation']);
assert.deepEqual(
  line.words.map((w) => w.at),
  [1000, 1500],
);

const { captions, validMarks } = await source('watch');
assert.deepEqual(captions('WEBVTT\n\n00:01.000 --> 00:02.500\nFirst'), [[1, 2.5, 'First']]);
assert.throws(() => captions('00:02.000 --> 00:01.000\nBackwards'));
assert.deepEqual(validMarks([3, 1, -1, 'text', Infinity]), [1, 3]);
