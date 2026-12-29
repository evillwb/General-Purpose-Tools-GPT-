import { photoEditor } from './photo-editor.js';
export function creative({ $, el, block, btn, text, sizes }) {
  const api = window.HubPhotos;
  const panel = block('stack studio');
  const mode = el(
    'select',
    {},
    Object.entries({
      edit: 'Edit photo',
      cutout: 'Remove background',
      resize: 'Resize photos',
      convert: 'Convert photos',
      clean: 'Remove photo metadata',
      compress: 'Compress images',
      scan: 'Photos to PDF',
      qr: 'Create QR code',
    }).map(([value, label]) => el('option', { value }, label)),
  );
  const input = el('input', { type: 'file', accept: 'image/jpeg,image/png,image/webp', multiple: true });
  const field = (title, node) => el('label', {}, title, node);
  const num = (value, max = 12000) => el('input', { type: 'number', min: 1, max, value });
  const width = num(1920),
    height = num(1920),
    budget = num(500, 32768);
  const turn = el(
    'select',
    {},
    [0, 90, 180, 270].map((n) => el('option', { value: n }, n + '°')),
  );
  const type = el(
    'select',
    {},
    ['jpeg', 'webp', 'png'].map((x) => el('option', { value: 'image/' + x }, x.toUpperCase())),
  );
  const adjust = photoEditor({ el, block, text, btn, field, type });
  const wifi = el('input', { type: 'checkbox' });
  const value = el('input', { type: 'text', maxLength: 1000, autocomplete: 'off' });
  const password = el('input', { type: 'password', maxLength: 128, autocomplete: 'off' });
  const status = text('p', '');
  status.setAttribute('role', 'status');
  const preview = el('img', { hidden: true, alt: 'Output preview', className: 'output-preview' });
  const settings = block('stack');
  const actions = block('stack');
  let worker,
    url = '',
    poll;
  const run = btn('Create copy', start, 'primary');
  function options() {
    const m = mode.value;
    type.options[2].disabled = m === 'compress';
    if (type.selectedOptions[0]?.disabled) type.value = 'image/jpeg';
    if (m === 'edit' || m === 'cutout') {
      settings.replaceChildren(adjust.show(m === 'cutout'));
    } else if (m === 'qr') {
      settings.replaceChildren(
        el('label', { className: 'row net-toggle' }, wifi, 'Wi-Fi network (WPA/WPA2)'),
        field(wifi.checked ? 'Network name' : 'Link or text', value),
      );
      if (wifi.checked) settings.append(field('Password', password));
    } else {
      settings.replaceChildren(field('Choose up to 50 still images', input));
      if (m === 'resize')
        settings.append(block('cut-grid', field('Max width', width), field('Max height', height)));
      if (m === 'compress') settings.append(field('Target KiB per image', budget));
      if (m !== 'scan') settings.append(field('Format', type));
      settings.append(
        field('Rotation', turn),
        text(
          'small',
          m === 'scan'
            ? 'One page per image in picker order.'
            : 'Photos are re-encoded without original metadata. Multiple images are saved in a ZIP.',
        ),
      );
    }
    run.textContent = m === 'qr' ? 'Generate QR code' : m === 'scan' ? 'Create PDF' : 'Create copy';
  }
  mode.onchange = wifi.onchange = options;
  function clear() {
    if (url) URL.revokeObjectURL(url);
    url = '';
    preview.hidden = true;
    preview.removeAttribute('src');
    password.value = '';
    value.value = '';
    input.value = '';
    adjust.clear();
  }
  function edit(msg = '') {
    clearTimeout(poll);
    worker?.terminate();
    worker = null;
    mode.disabled = settings.hidden = false;
    status.textContent = msg;
    options();
    actions.replaceChildren(run);
  }
  function result() {
    const s = JSON.parse(api.status());
    if (s.state === 'idle') {
      share.hidden = !s.share;
      clear();
      edit(s.message);
      return;
    }
    if (s.state !== 'ready') {
      actions.replaceChildren();
      status.textContent = s.message || 'Choose a destination…';
      poll = setTimeout(result, 450);
      return;
    }
    status.textContent = s.name + ' · ' + sizes(s.bytes);
    actions.replaceChildren(
      btn(
        'Save As',
        () => {
          api.save();
          result();
        },
        'primary',
      ),
      ...(['edit', 'cutout'].includes(mode.value)
        ? [
            btn('Edit again', () => {
              api.cancel();
              if (url) URL.revokeObjectURL(url);
              url = '';
              preview.hidden = true;
              preview.removeAttribute('src');
              edit();
            }),
          ]
        : []),
      btn('Discard', () => {
        api.cancel();
        clear();
        edit();
      }),
    );
  }
  function start() {
    const m = mode.value,
      tuning = m === 'edit' || m === 'cutout',
      files = tuning ? [adjust.file()] : m === 'qr' ? [] : Array.from(input.files);
    const bad = (msg) => {
      status.textContent = msg;
    };
    if (tuning && !files[0]) return bad('Choose an image and wait for its preview.');
    if (tuning && adjust.pending()) return bad('Tap Apply crop or Full frame before exporting.');
    if (
      m !== 'qr' &&
      (!files.length || files.length > 50 || files.reduce((n, f) => n + f.size, 0) > 128 * 1024 * 1024)
    )
      return bad('Choose 1–50 images up to 128 MB combined.');
    if (m === 'resize' && [width, height].some((x) => !x.value || !x.validity.valid))
      return bad('Enter dimensions from 1 to 12000 pixels.');
    if (m === 'compress' && (!budget.value || !budget.validity.valid))
      return bad('Enter a target from 1 to 32768 KiB.');
    if (m === 'qr' && (!value.value.trim() || (wifi.checked && !password.value)))
      return bad('Complete the QR details.');
    const escape = (x) => x.replace(/[\\;,":]/g, '\\$&');
    const content =
      m !== 'qr'
        ? ''
        : wifi.checked
          ? 'WIFI:T:WPA;S:' + escape(value.value) + ';P:' + escape(password.value) + ';;'
          : value.value;
    const mime = tuning
      ? adjust.settings().type
      : m === 'scan'
        ? 'image/jpeg'
        : m === 'qr'
          ? 'image/png'
          : type.value;
    const ext = m === 'scan' ? 'pdf' : mime === 'image/jpeg' ? 'jpg' : mime.split('/')[1];
    if (!api.beginAsset(m === 'qr' ? 'QR code' : 'Photos', ext, files.length > 1 && m !== 'scan'))
      return bad('Check free space and try again.');
    share.hidden = true;
    mode.disabled = settings.hidden = true;
    status.textContent = 'Working on this phone…';
    const fail = (msg) => {
      api.cancel();
      clear();
      edit(msg);
    };
    actions.replaceChildren(btn('Cancel', () => fail('Canceled.')));
    try {
      worker = new Worker('/creative-worker.js');
      worker.onerror = () => fail('Try updating Android System WebView or use classic Phone tools.');
      worker.onmessage = ({ data, target }) => {
        if (target !== worker) return;
        if (data.error) return fail(data.error);
        if (data.preview) {
          url = URL.createObjectURL(data.preview);
          preview.hidden = false;
          preview.src = url;
        }
        if (data.progress) status.textContent = data.progress;
        if (data.chunk) {
          if (!api.append(data.chunk, data.first)) return fail('Output too large or storage full.');
          worker.postMessage('next');
        }
        if (data.done) {
          worker.terminate();
          worker = null;
          api.finish();
          result();
          password.value = '';
          value.value = '';
        }
      };
      worker.postMessage({
        files,
        mode: m,
        adjustments: tuning ? adjust.settings() : null,
        type: mime,
        turn: +turn.value,
        width: +width.value,
        height: +height.value,
        budget: +budget.value * 1024,
        value: content,
      });
    } catch {
      fail('Unable to start photo tools.');
    }
  }
  const share = btn('Share saved copy', () => api.share());
  share.hidden = true;
  panel.append(
    block('box stack studio-source', field('Tool', mode), settings, preview, status, actions, share),
  );
  edit();
  return {
    select(kind) {
      if (!mode.disabled) {
        mode.value = kind;
        options();
      }
    },
    render() {
      $('stats').textContent = 'On this phone · No internet required';
      $('content').append(panel);
    },
  };
}
