export async function readFile(url, limit) {
  const res = await fetch(url, { cache: 'no-store' });
  if (!res.ok || !res.body) throw Error('Choose a readable file from device storage.');
  const reader = res.body.getReader(),
    chunks = [];
  let size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    if ((size += value.length) > limit) {
      await reader.cancel();
      throw Error('File too large. Choose a smaller document.');
    }
    chunks.push(value);
  }
  return new Uint8Array(await new Blob(chunks).arrayBuffer());
}

export function pages(range, n, limit) {
  const picks = [];
  for (const token of (range.trim() || '1-' + n).split(',')) {
    const match = token.trim().match(/^(\d+)(?:\s*-\s*(\d+))?$/);
    if (!match) throw Error('Enter pages like 1, 3-5.');
    const first = Number(match[1]),
      last = Number(match[2] || first);
    if (first < 1 || last < first || last > n)
      throw Error('Choose increasing ranges within pages 1 to ' + n + '.');
    if (picks.length + last - first + 1 > limit) throw Error('Choose up to ' + limit + ' pages.');
    for (let i = first; i <= last; i++) picks.push(i);
  }
  return picks;
}
