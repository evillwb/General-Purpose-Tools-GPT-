import { generator } from './speech.js';
// Parse the timed text subset. Ignore styling, cue settings, and external resources.
export function captions(raw) {
  if (raw.length > 2000000) throw Error('Choose subtitles under 2 MB.');
  const rows = [];
  const seconds = (h, m, s, ms) =>
    Number(h || 0) * 3600 + Number(m) * 60 + Number(s) + Number(ms) / 1000;
  for (const part of raw
    .replace(/^\uFEFF/, '')
    .replace(/\r\n?/g, '\n')
    .split(/\n[ \t]*\n/)) {
    const m = part
      .trim()
      .match(
        /^(?:[^\n]*\n)?(?:(\d{1,3}):)?([0-5]\d):([0-5]\d)[,.](\d{3})\s*-->\s*(?:(\d{1,3}):)?([0-5]\d):([0-5]\d)[,.](\d{3})[^\n]*\n([\s\S]+)/,
      );
    if (!m) continue;
    const start = seconds(...m.slice(1, 5)),
      end = seconds(...m.slice(5, 9));
    if (end > start) rows.push([start, end, m[9].slice(0, 2000).replace(/</g, '&lt;')]);
    if (rows.length > 15000) throw Error('Too many subtitle cues.');
  }
  if (!rows.length) throw Error('Choose a timed SRT or WebVTT file.');
  return rows;
}
export function validMarks(values) {
  return Array.isArray(values)
    ? values
        .filter((v) => Number.isFinite(v) && v >= 0 && v < 1e7)
        .slice(0, 100)
        .sort((a, b) => a - b)
    : [];
}
export function watchTools({
  el,
  btn,
  text,
  block,
  modal,
  dialog,
  duration,
  player,
  current,
  sourceFile,
}) {
  let track,
    start,
    end,
    version = 0;
  function reset() {
    version++;
    start = end = null;
    if (track) {
      track.mode = 'disabled';
      for (const cue of Array.from(track.cues || [])) track.removeCue(cue);
    }
    player().playbackRate = 1;
  }
  function tick() {
    const node = player();
    if (end != null && node.currentTime >= end && !node.seeking) node.currentTime = start;
  }
  function open() {
    const node = player(),
      id = current(),
      session = version;
    if (!id || !node.videoWidth) throw Error('Wait for a video to load.');
    const key = 'hub-marks-' + id;
    const marks = validMarks(JSON.parse(localStorage.getItem(key) || '[]'));
    const speed = el(
      'select',
      {},
      ...[0.5, 0.75, 1, 1.25, 1.5, 1.75, 2].map((n) => el('option', { value: n }, n + '×')),
    );
    speed.value = String(node.playbackRate);
    speed.onchange = () => {
      if (session === version) node.playbackRate = +speed.value;
    };
    const status = text('small', ''),
      times = block('row'),
      loop = text('small', '');
    const seek = (t) => {
      if (session === version) node.currentTime = Math.min(node.duration, Math.max(0, t));
      dialog.close();
    };
    const at = () => Math.round(node.currentTime * 1000) / 1000;
    function paint() {
      loop.textContent =
        start == null
          ? 'Loop off'
          : 'A ' + duration(start) + (end == null ? ' · Choose an end point' : ' → B ' + duration(end));
      times.replaceChildren(
        ...marks.map((v, i) =>
          block(
            'row',
            btn(duration(v), () => seek(v)),
            btn('Remove', () => {
              marks.splice(i, 1);
              store();
            }),
          ),
        ),
      );
    }
    function store() {
      localStorage.setItem(key, JSON.stringify(marks));
      paint();
    }
    const upload = el('input', {
      type: 'file',
      hidden: true,
      accept: '.vtt,.srt',
      onchange: async () => {
        try {
          const file = upload.files[0];
          if (!file) return;
          if (file.size > 2000000) throw Error('Choose subtitles under 2 MB.');
          const rows = captions(await file.text());
          if (version !== session) return;
          if (!track || ![...node.textTracks].includes(track))
            track = node.addTextTrack('subtitles', 'Local subtitles', '');
          track.mode = 'showing';
          for (const cue of Array.from(track.cues || [])) track.removeCue(cue);
          for (const row of rows) track.addCue(new VTTCue(...row));
          status.textContent = rows.length + ' cues · ' + file.name;
        } catch (e) {
          status.textContent = e.message;
        } finally {
          upload.value = '';
        }
      },
    });
    paint();
    modal(
      text('h2', 'Video controls'),
      block(
        'row',
        btn('−10s', () => seek(at() - 10)),
        btn('+10s', () => seek(at() + 10)),
        el('label', {}, 'Speed', speed),
      ),
      document.pictureInPictureEnabled
        ? btn('Picture in picture', async () => {
            if (session === version) {
              await node.requestPictureInPicture();
              dialog.close();
            }
          })
        : null,
      block(
        'row',
        upload,
        btn('Open SRT / VTT', () => upload.click()),
        btn('Toggle subtitles', () => {
          if (track && track.cues?.length) track.mode = track.mode === 'showing' ? 'hidden' : 'showing';
          else status.textContent = 'Open a subtitle file first.';
        }),
      ),
      generator({
        el,
        text,
        btn,
        block,
        dialog,
        node,
        status,
        sourceFile: () => sourceFile(id),
        apply(raw) {
          if (session !== version) return;
          if (!track || ![...node.textTracks].includes(track))
            track = node.addTextTrack('subtitles', 'Local subtitles', '');
          track.mode = 'showing';
          for (const cue of Array.from(track.cues || [])) track.removeCue(cue);
          for (const row of captions(raw)) track.addCue(new VTTCue(...row));
        },
      }),
      status,
      text('h3', 'Loop a section'),
      loop,
      block(
        'row',
        btn('Set A', () => {
          start = at();
          end = null;
          dialog.close();
        }),
        btn('Set B', () => {
          if (start == null || at() - start < 0.5)
            throw Error('Set A first, then B at least half a second later.');
          end = at();
          seek(start);
        }),
        btn('Clear loop', () => {
          start = end = null;
          paint();
        }),
      ),
      text('h3', 'Bookmarks'),
      btn('Bookmark position', () => {
        const v = at();
        if (session !== version || marks.length >= 100)
          throw Error('Reopen video controls or remove a bookmark.');
        if (!marks.includes(v)) {
          marks.push(v);
          marks.sort((a, b) => a - b);
          store();
        }
      }),
      times,
    );
  }
  return { open, reset, tick };
}
