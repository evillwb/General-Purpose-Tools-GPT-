const isDesktop = location.hostname === 'gpt-hub.invalid' && !!window.chrome?.webview;
const localTools = Object.entries({
  resize: 'Resize photos',
  convert: 'Convert photos',
  clean: 'Remove photo metadata',
  scan: 'Scan to PDF',
  qr: 'Create QR code',
}).map(([mode, name]) => ({
  id: 'local-' + mode,
  mode,
  name,
  category: 'On device',
  missing: [],
  description: {
    resize: 'Fit within a maximum width and height.',
    convert: 'Save as JPG, PNG or WebP.',
    clean: 'Rebuild images without EXIF or GPS.',
    scan: 'Crop, rotate and combine camera photos.',
    qr: 'Share a link or Wi-Fi network.',
  }[mode],
}));
let connected = false,
  remote = [],
  extras = [];
function refreshGrid() {
  tools = remote;
  renderGrid();
}
async function reconnect() {
  try {
    remote = await api('/api/tools', { signal: AbortSignal.timeout(5000) });
    connected = true;
    $('#notice').textContent = '';
    (await api('/api/jobs', { signal: AbortSignal.timeout(5000) })).forEach(track);
  } catch {
    connected = false;
    $('#notice').textContent = 'Server offline · On-device tools are ready.';
  }
  refreshGrid();
}
function device({ mode, name }) {
  const urls = [],
    options = h('div', { class: 'fields' }),
    pages = h('div', { class: 'field' }),
    out = h('div', { class: 'field', role: 'status' });
  const url = (blob) => {
    const s = URL.createObjectURL(blob);
    urls.push(s);
    return s;
  };
  function input(label, type = 'text', value = '') {
    const el = Array.isArray(type)
      ? h(
          'select',
          {},
          type.map(([v, t]) => h('option', { value: v }, t)),
        )
      : h('input', { type, value });
    options.append(h('label', { class: 'field' }, label, el));
    return el;
  }
  const qr = mode === 'qr',
    scan = mode === 'scan',
    rows = new Map();
  let kind, text, pass, width, height, fmt;
  if (qr) {
    kind = input('Content', [
      ['url', 'Web address'],
      ['wifi', 'Wi-Fi · WPA/WPA2'],
    ]);
    text = input('URL or network name');
    pass = input('Wi-Fi password', 'password');
    kind.onchange = () => (pass.parentElement.hidden = kind.value === 'url');
    kind.onchange();
  }
  if (mode === 'resize') {
    width = input('Max width (px)', 'number', 1600);
    height = input('Max height (px)', 'number', 1600);
  }
  if (['resize', 'convert'].includes(mode))
    fmt = input('Save as', [
      ['image/jpeg', 'JPG'],
      ['image/png', 'PNG'],
      ['image/webp', 'WebP'],
    ]);
  const picker = qr
    ? null
    : filePicker({
        accept: ['.jpg', '.jpeg', '.png', '.webp'],
        onchange: (files) => {
          if (!scan) return;
          pages.replaceChildren(
            ...files.map((file) => {
              if (!rows.has(file)) {
                const img = h('img', {
                  src: url(file),
                  style: 'max-width:100%;max-height:165px;display:block;margin:auto',
                });
                const row = { angle: 0, crop: [0, 0, 0, 0] };
                const controls = ['Left', 'Top', 'Right', 'Bottom'].map((side, i) =>
                  h(
                    'label',
                    { style: 'flex:1;min-width:55px' },
                    side + ' %',
                    h('input', {
                      type: 'number',
                      min: 0,
                      max: 95,
                      value: 0,
                      oninput: (e) => {
                        row.crop[i] = +e.target.value;
                        const [l, t, r, b] = row.crop;
                        img.style.clipPath = 'inset(' + [t, r, b, l].join('% ') + '%)';
                      },
                    }),
                  ),
                );
                row.el = h(
                  'div',
                  { class: 'field' },
                  h('div', { style: 'height:175px;overflow:hidden' }, img),
                  h(
                    'button',
                    {
                      onclick: () => {
                        row.angle = (row.angle + 90) % 360;
                        img.style.transform = 'rotate(' + row.angle + 'deg)';
                      },
                    },
                    'Rotate 90°',
                  ),
                  h('div', { class: 'row' }, controls),
                );
                rows.set(file, row);
              }
              return rows.get(file).el;
            }),
          );
        },
      });
  let worker;
  const run = h(
    'button',
    {
      class: 'main',
      onclick: () => {
        const files = (picker?.files || []).map((file) => ({
          file,
          angle: rows.get(file)?.angle || 0,
          crop: rows.get(file)?.crop || [0, 0, 0, 0],
        }));
        const esc = (v) => v.replace(/[\\;,":]/g, '\\$&');
        const value =
          qr && kind.value === 'wifi'
            ? 'WIFI:T:WPA;S:' + esc(text.value) + ';P:' + esc(pass.value) + ';;'
            : text?.value;
        if (
          qr
            ? !text.value || (kind.value === 'url' && !/^https?:\/\/\S+$/i.test(value))
            : !files.length || (width && !(+width.value >= 1 && +height.value >= 1))
        ) {
          out.textContent = 'Check the inputs and try again.';
          return;
        }
        out.textContent = 'Working on this device…';
        run.disabled = true;
        worker = new Worker('/device-worker.js');
        const stop = (msg) => {
          if (msg) out.textContent = msg;
          run.disabled = false;
          worker.terminate();
        };
        worker.onerror = () => stop('Processing failed. Try a smaller image.');
        worker.onmessage = ({ data: d }) => {
          if (d.error || d.done) return stop(d.error);
          if (!out.children.length) out.replaceChildren();
          const href = url(d.blob),
            file = new File([d.blob], d.name, { type: d.blob.type });
          if (qr)
            out.append(h('img', { src: href, style: 'max-width:100%;margin:auto', alt: 'QR code' }));
          out.append(h('a', { href, download: d.name }, 'Save ' + d.name));
          if (navigator.canShare?.({ files: [file] }))
            out.append(
              h(
                'button',
                { onclick: () => navigator.share({ files: [file] }).catch(() => {}) },
                'Share',
              ),
            );
        };
        worker.postMessage({
          mode,
          files,
          width: +width?.value,
          height: +height?.value,
          format: fmt?.value,
          value,
        });
      },
    },
    'Process on device',
  );
  openDialog(
    name,
    h('small', { class: 'good' }, 'On device · Files stay here'),
    picker?.el,
    options,
    pages,
    run,
    out,
  );
  $('#dialog').addEventListener(
    'close',
    () => {
      worker?.terminate();
      urls.forEach((v) => URL.revokeObjectURL(v));
    },
    { once: true },
  );
}
addEventListener('online', reconnect);
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && (isDesktop || navigator.onLine)) reconnect();
});
addEventListener('offline', () => {
  if (isDesktop) return;
  connected = false;
  refreshGrid();
});
setInterval(() => {
  if (!document.hidden && !connected && (isDesktop || navigator.onLine)) reconnect();
}, 10000);
