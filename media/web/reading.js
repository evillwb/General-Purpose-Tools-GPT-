export function readingCopy(file, name, progress) {
  const ext = name.toLowerCase().split('.').pop();
  if (!['pdf', 'epub', 'cbr'].includes(ext)) return file;
  return new Promise((resolve, reject) => {
    const worker = new Worker('/book-worker.js');
    const timer = setTimeout(() => finish(null, 'Reading copy timed out.'), 180000);
    function finish(book, error) {
      clearTimeout(timer);
      worker.terminate();
      if (error) reject(Error(error));
      else resolve(book);
    }
    worker.onmessage = ({ data }) =>
      data.action
        ? null
        : data.progress
          ? progress('Preparing page ' + data.progress)
          : finish(data.book, data.error);
    worker.onerror = () => finish(null, 'Book engine unavailable.');
    worker.postMessage({ file, ext });
  });
}

export function series(name) {
  const m =
    name.match(
      /^(.*?)[\s._-]*(?:(?:vol(?:ume)?|v)[. _-]*(\d+))?[\s._-]*(?:ch(?:apter)?|c|#)[. _-]*(\d+(?:\.\d+)?)/i,
    ) || name.match(/^(.*?)[\s._-]+(?:(?:v(?:ol(?:ume)?)?)[. _-]*(\d+)[\s._-]+)?(\d+(?:\.\d+)?)$/i);
  return m && m[1].trim()
    ? { series: m[1].trim(), volume: +m[2] || 0, chapter: +m[3] }
    : { series: '', volume: 0, chapter: 0 };
}

export function bubble(img, { el, btn, text, block }) {
  const ui = el('dialog', { className: 'bubble' });
  const canvas = el('canvas', {}),
    ctx = canvas.getContext('2d');
  const scale = Math.min(1, 1800 / Math.max(img.naturalWidth, img.naturalHeight));
  canvas.width = Math.max(1, img.naturalWidth * scale);
  canvas.height = Math.max(1, img.naturalHeight * scale);
  function paint() {
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
  }
  paint();
  const lang = el(
    'select',
    { ariaLabel: 'Read language' },
    ...['Japanese', 'Chinese', 'English'].map((title, i) =>
      el('option', { value: ['jpn', 'chi_sim', 'eng'][i] }, title),
    ),
  );
  const target = el(
    'select',
    { ariaLabel: 'Translate to' },
    ...['English', 'Chinese', 'Japanese', 'Malay', 'Spanish'].map((title, i) =>
      el('option', { value: ['en', 'zh', 'ja', 'ms', 'es'][i] }, title),
    ),
  );
  const input = el('textarea', { rows: 3, placeholder: 'Recognized text • edit before translating' });
  const status = text('p', 'Drag a rectangle around one speech bubble, then read it.');
  let start, region, worker;
  function point(e) {
    const r = canvas.getBoundingClientRect();
    return [
      Math.min(canvas.width, Math.max(0, ((e.clientX - r.left) * canvas.width) / r.width)),
      Math.min(canvas.height, Math.max(0, ((e.clientY - r.top) * canvas.height) / r.height)),
    ];
  }
  canvas.onpointerdown = (e) => {
    canvas.setPointerCapture(e.pointerId);
    start = point(e);
    region = null;
    paint();
  };
  canvas.onpointermove = (e) => {
    if (!start) return;
    const [x, y] = point(e),
      [a, b] = start;
    region = [Math.min(a, x), Math.min(b, y), Math.abs(x - a), Math.abs(y - b)];
    paint();
    ctx.strokeStyle = '#00a693';
    ctx.lineWidth = 4;
    ctx.strokeRect(...region);
  };
  canvas.onpointerup = (e) => {
    canvas.onpointermove(e);
    start = null;
  };
  canvas.onpointercancel = () => {
    start = null;
  };
  const read = btn('Read selection', async () => {
    if (!region || region[2] < 6 || region[3] < 6) {
      status.textContent = 'Select a larger area.';
      return;
    }
    const crop = el('canvas', {}),
      [x, y, w, h] = region,
      ratio = Math.min(2 / scale, 1800 / Math.max(w, h));
    crop.width = w * ratio;
    crop.height = h * ratio;
    crop
      .getContext('2d')
      .drawImage(img, x / scale, y / scale, w / scale, h / scale, 0, 0, crop.width, crop.height);
    status.textContent = 'Reading on device…';
    worker?.terminate();
    const job = (worker = new Worker('/bubble-worker.js'));
    job.onmessage = ({ data }) => {
      input.value = data.text || '';
      status.textContent =
        data.error || (input.value ? 'Review the recognized text.' : 'Try a tighter selection.');
      job.terminate();
    };
    job.onerror = () => {
      status.textContent = 'OCR worker unavailable.';
      job.terminate();
    };
    crop.toBlob((blob) => job.postMessage({ blob, lang: lang.value }));
  });
  const translate = btn('Translate', async () => {
    const from = { eng: 'en', chi_sim: 'zh', jpn: 'ja' }[lang.value],
      to = target.value,
      q = input.value.trim();
    if (!q || from === to) {
      status.textContent = 'Check text and select a different language.';
      return;
    }
    try {
      if (window.Translator) {
        const options = { sourceLanguage: from, targetLanguage: to };
        if ((await Translator.availability(options)) !== 'unavailable') {
          const translator = await Translator.create(options);
          try {
            status.textContent = await translator.translate(q);
            return;
          } finally {
            translator.destroy();
          }
        }
      }
    } catch {}
    if (new TextEncoder().encode(q).length > 500) {
      status.textContent = 'Select a shorter bubble (500 UTF-8 bytes maximum).';
      return;
    }
    if (
      !confirm(
        'Send this text to MyMemory for online translation? Public translations may be retained. Do not send private text.',
      )
    )
      return;
    status.textContent = 'Translating…';
    try {
      const result = window.HubDownloads
        ? await fetch('/api/reader/translate?' + new URLSearchParams({ from, to, q }), {
            cache: 'no-store',
          })
        : await fetch('/api/reader/translate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ from, to, q }),
          });
      if (!result.ok) throw Error();
      status.textContent = (await result.json()).text;
    } catch {
      status.textContent = 'Online translation unavailable. Check connection or daily quota.';
    }
  });
  ui.append(
    block(
      'row',
      text('h2', 'Speech bubble'),
      btn('Close', () => ui.close()),
    ),
    canvas,
    block('row', lang, read),
    input,
    block('row', target, translate),
    status,
  );
  ui.onclose = () => {
    worker?.terminate();
    ui.remove();
  };
  document.body.append(ui);
  ui.showModal();
}
