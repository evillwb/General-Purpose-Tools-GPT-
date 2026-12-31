export function parseLyrics(input) {
  const raw = input
    .replace(/^\uFEFF/, '')
    .replace(/\r\n?/g, '\n')
    .trim();
  const cues = [];
  for (const chunk of raw.split(/\n[ \t]*\n/)) {
    const m = chunk.match(/^(?:\d+\n)?(\d+):([0-5]\d):([0-5]\d)[,.](\d{3})\s*-->[^\n]*\n([\s\S]+)/);
    if (m)
      for (const line of m[5].split('\n'))
        cues.push(
          '[' + String(+m[1] * 60 + +m[2]).padStart(2, '0') + ':' + m[3] + '.' + m[4] + ']' + line,
        );
  }
  const lrc = cues.length ? cues.join('\n') : raw;
  const grouped = new Map();
  for (const row of lrc.split('\n')) {
    const stamps = /\[(\d+):([0-5]\d)(?:\.(\d{1,3}))?\]/g;
    const line = row.replace(stamps, '').trim();
    for (const [, min, sec, frac = ''] of row.matchAll(stamps)) {
      const at = Number(min) * 60000 + Number(sec) * 1000 + Number(frac.padEnd(3, '0'));
      if (!line || !Number.isSafeInteger(at)) continue;
      if (!grouped.has(at)) grouped.set(at, []);
      grouped.get(at).push(line);
    }
  }
  const lines = [];
  for (const [at, parts] of [...grouped].sort((a, b) => a[0] - b[0])) {
    const previous = lines.at(-1);
    if (previous && at - previous.at > 5000)
      lines.push({ at: previous.at + 3500, parts: ['• • •'], break: true });
    lines.push({ at, parts });
  }
  const offsetMs = Math.max(
    -10000,
    Math.min(10000, Number(lrc.match(/^\[offset:([+-]?\d+)\]/im)?.[1] || 0)),
  );
  return { lines, offsetMs, lrc: lrc.replace(/^\[offset:[+-]?\d+\]\s*/gim, '') };
}
