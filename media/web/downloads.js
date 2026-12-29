// The network bridge only exists on the APK's bundled, trusted page.
export function downloader({ $, el, block, btn, text, note, sizes, duration, go, add, visible }) {
  const api = window.HubDownloads;
  if (!api) return null;
  const tab = el('button', { id: 'internet' }, 'Downloads');
  document.querySelector('nav').append(tab);
  document.querySelector('nav').classList.add('with-downloads');
  const form = block('stack box net-form');
  const url = el('textarea', {
    rows: 3,
    placeholder: 'https://example.org/video.mp4',
    spellcheck: false,
    autocomplete: 'off',
    maxLength: 83000,
  });
  const wifi = el('input', { type: 'checkbox' });
  const review = block('stack');
  const history = block('stack');
  const destination = el(
    'select',
    {},
    el('option', { value: 'library' }, 'Offline library'),
    el('option', { value: 'folder' }, 'Selected folder'),
  );
  const folder = btn('Choose folder', () => api.folder());
  const selectedFolder = text('small', '');
  const warning = text('small', '');
  warning.className = 'net-warning';
  warning.setAttribute('role', 'alert');
  const status = text('small', '');
  let waiting = false,
    selected = [],
    last = '',
    importing = null;
  const failed = new Map();
  function chooseFolder() {
    folder.hidden = selectedFolder.hidden = destination.value !== 'folder';
  }
  destination.onchange = chooseFolder;
  chooseFolder();
  function showError(message) {
    warning.textContent = message;
  }
  function resetReview() {
    waiting = false;
    api.cancelPreview();
    selected = [];
    inspect.textContent = 'Check links';
    review.replaceChildren();
    showError('');
  }
  url.oninput = resetReview;
  wifi.onchange = () => api.wifi(wifi.checked);
  const inspect = btn(
    'Check links',
    () => {
      if (waiting) return resetReview();
      resetReview();
      const problem = api.preview(url.value.trim());
      if (problem) return showError(problem);
      waiting = true;
      inspect.textContent = 'Cancel check';
      review.append(text('small', 'Checking formats and file sizes…'));
    },
    'primary',
  );
  form.append(
    el('label', {}, 'Public HTTPS links · up to 10, one per line', url),
    text(
      'small',
      'Direct links, public Mastodon posts, and pages with downloadable media. Streaming players such as YouTube are unsupported.',
    ),
    block('row', el('label', { className: 'row net-toggle' }, wifi, 'Wi-Fi only'), inspect),
    warning,
  );
  function present(rows) {
    waiting = false;
    inspect.textContent = 'Check again';
    review.replaceChildren();
    for (const [i, row] of rows.entries()) {
      const title = i + 1 + ' · ' + row.host;
      if (row.error || !row.choices?.length) {
        review.append(
          block('box', text('strong', title), text('small', row.error || 'No supported file.')),
        );
        continue;
      }
      const check = el('input', { type: 'checkbox', checked: true });
      const variants = el(
        'select',
        {},
        row.choices.map((o, n) =>
          el(
            'option',
            { value: n },
            [o.quality, o.type, o.size > 0 ? sizes(o.size) : 'Unknown size'].join(' · '),
          ),
        ),
      );
      const name = text('small', '');
      const output = el('select', {});
      const details = () => {
        const variant = row.choices[variants.selectedIndex];
        name.textContent =
          variant.name + (variant.host && variant.host !== row.host ? ' · ' + variant.host : '');
        output.replaceChildren(el('option', { value: 'original' }, 'Original file'));
        if (/\.(mp4|m4v|mov|mkv|m4a)$/i.test(variant.name)) {
          output.append(el('option', { value: 'audio' }, 'Extract AAC audio to M4A'));
          if (!/\.m4a$/i.test(variant.name))
            output.append(el('option', { value: 'mp4' }, 'Repack H.264 + AAC as MP4'));
        }
        output.hidden = output.options.length === 1;
      };
      variants.onchange = details;
      details();
      review.append(
        block(
          'box stack',
          el('label', { className: 'row net-toggle' }, check, title),
          name,
          variants,
          output,
        ),
      );
      selected.push(() =>
        check.checked
          ? {
              token: row.choices[variants.selectedIndex].token,
              mode: output.value,
              toFolder: destination.value === 'folder',
            }
          : null,
      );
    }
    if (!selected.length) return;
    if (
      rows.some(
        (r) =>
          r.choices &&
          !r.choices[0].name.match(/\.(mp3|mp4|m4a|wav|ogg|opus|webm|flac|mkv|mov|aac|m4v)$/i),
      )
    ) {
      destination.value = 'folder';
      chooseFolder();
    }
    const error = el('small', { className: 'net-warning' });
    review.append(
      block(
        'box stack',
        el('label', {}, 'Save to', destination),
        folder,
        selectedFolder,
        text(
          'small',
          'Only save files you have permission to download. Conversion requires compatible source tracks.',
        ),
        error,
        btn(
          'Download selected',
          () => {
            const batch = selected.map((f) => f()).filter(Boolean);
            const problem = api.enqueue(JSON.stringify(batch));
            if (problem) {
              error.textContent = problem;
              return;
            }
            resetReview();
            url.value = '';
            note('Added to Downloads.');
            tick();
          },
          'primary',
        ),
      ),
    );
  }
  function action(j, cmd) {
    if (
      cmd === 'remove' &&
      !confirm('Remove this task and discard any unfinished copy? Saved files stay in place.')
    )
      return;
    if (cmd === 'restart' && !confirm('Discard partial data and start from the beginning?')) return;
    const problem = api.action(j.id, cmd);
    if (problem) note(problem);
    else failed.delete(j.id);
    last = '';
    tick();
  }
  function task(j) {
    const controls = block('row');
    const running = ['running', 'queued'].includes(j.state);
    const size = j.outputBytes || j.size;
    const stats = [
      j.destination,
      j.state === 'done'
        ? sizes(size)
        : sizes(j.bytes || 0) + ' / ' + (size > 0 ? sizes(size) : 'unknown'),
    ];
    if (j.state === 'running' && j.speed > 0) {
      stats.push(sizes(j.speed) + '/s');
      if (j.size > j.bytes)
        stats.push(duration(Math.max(1, Math.ceil((j.size - j.bytes) / j.speed))) + ' left');
    }
    if (running && !j.saving) controls.append(btn('Pause', () => action(j, 'pause')));
    if (['failed', 'paused'].includes(j.state)) {
      controls.append(btn(j.bytes ? 'Resume' : 'Retry', () => action(j, 'resume')));
      if (j.bytes) controls.append(btn('Restart', () => action(j, 'restart')));
    }
    if (j.state === 'ready' && failed.has(j.id))
      controls.append(
        btn('Retry import', () => {
          failed.delete(j.id);
          tick();
        }),
      );
    if (!running && importing !== j.id) controls.append(btn('Remove', () => action(j, 'remove'), 'bad'));
    const progress = el('progress', {});
    if (j.size > 0) {
      progress.max = j.size;
      progress.value = j.bytes || 0;
    }
    const label = failed.get(j.id) || (importing === j.id ? 'Adding to library…' : j.message || j.state);
    return block(
      'box stack',
      text('strong', j.name),
      text('small', stats.join(' · ')),
      running ? progress : null,
      text('p', label),
      controls,
    );
  }
  async function finish(j) {
    importing = j.id;
    try {
      const res = await fetch('/internet/' + j.id, { cache: 'no-store' });
      if (!res.ok) throw Error('Unable to open this download.');
      const blob = await res.blob();
      if (blob.size !== j.outputBytes) throw Error('Incomplete offline copy.');
      const added = await add(blob, j.name);
      const error = api.action(j.id, 'imported');
      if (error) throw Error(error);
      if (visible()) note(added ? 'Saved to library.' : 'Identical file already in library.');
    } catch (e) {
      failed.set(j.id, e.message || 'Free space and retry import.');
    } finally {
      importing = null;
      last = '';
    }
  }
  function tick() {
    if (document.hidden) return;
    if (waiting) {
      const result = api.reviewed();
      if (result) present(JSON.parse(result));
    }
    const raw = api.jobs();
    if (!raw || raw === last) return;
    last = raw;
    const state = JSON.parse(raw);
    wifi.checked = state.wifi;
    selectedFolder.textContent = state.folder || 'No folder chosen';
    const jobs = state.jobs;
    const next = jobs.find((j) => j.state === 'ready' && !failed.has(j.id));
    if (next && !importing) finish(next);
    status.textContent =
      jobs.filter((j) => ['queued', 'running'].includes(j.state)).length +
      ' active · ' +
      jobs.length +
      ' total';
    history.replaceChildren(...jobs.slice().reverse().map(task));
  }
  function receive() {
    const incoming = api.shared();
    if (incoming == null) return;
    if (incoming) {
      resetReview();
      url.value = (incoming.match(/https:\/\/[^\s<>"']+/gi) || [incoming]).join('\n');
    }
    go('internet');
  }
  return {
    start() {
      window.receiveDownload = receive;
      receive();
      tick();
      document.addEventListener('visibilitychange', tick);
      setInterval(tick, 900);
    },
    render() {
      $('stats').textContent = 'On this phone · No laptop required';
      $('content').append(form, review, block('row', text('h2', 'Queue & history'), status), history);
      last = '';
      tick();
    },
  };
}
