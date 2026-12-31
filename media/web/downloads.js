// The network bridge only exists on the APK's bundled, trusted page.
export function downloader({
  dialog,
  modal,
  $,
  el,
  block,
  btn,
  text,
  note,
  sizes,
  duration,
  go,
  add,
  visible,
  lists,
  createList,
}) {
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
  let jobs = [];
  const find = el('input', {
    type: 'search',
    className: 'grow',
    placeholder: 'Find a download',
    oninput: drawHistory,
  });
  const scope = el(
    'select',
    { ariaLabel: 'Download status', onchange: drawHistory },
    ...Object.entries({
      all: 'All tasks',
      active: 'Active',
      attention: 'Needs attention',
      done: 'Completed',
    }).map(([value, label]) => el('option', { value }, label)),
  );
  const retryVisible = btn('Retry failed', () => {
    const batch = retryVisible.jobs;
    if (
      !batch.length ||
      !confirm('Retry ' + batch.length + ' failed downloads using their saved settings?')
    )
      return;
    const issues = [];
    for (const job of batch) {
      const message = api.action(job.id, 'resume');
      if (message) issues.push(message);
    }
    last = '';
    tick();
    if (issues.length) note(issues[0]);
  });
  const filters = block('row', find, scope, retryVisible);
  function drawHistory() {
    filters.hidden = !jobs.length;
    const term = find.value.trim().toLowerCase();
    const shown = jobs.filter((j) => {
      const group =
        j.state === 'done'
          ? 'done'
          : ['failed', 'paused'].includes(j.state) || failed.has(j.id)
            ? 'attention'
            : 'active';
      return (
        (scope.value === 'all' || scope.value === group) &&
        [j.name, j.destination, j.quality, lists().find((l) => l.id === j.listId)?.name]
          .join(' ')
          .toLowerCase()
          .includes(term)
      );
    });
    retryVisible.jobs = shown.filter((job) => job.state === 'failed').slice(0, 10);
    retryVisible.hidden = retryVisible.jobs.length < 2;
    retryVisible.textContent = 'Retry failed (' + retryVisible.jobs.length + ')';
    history.replaceChildren(...shown.reverse().map(task));
    if (jobs.length && !shown.length) history.append(text('small', 'No downloads match these filters.'));
  }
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
  const collection = block('stack box net-list');
  collection.hidden = true;
  let index = null,
    offset = 0,
    reviewing = [];
  const target = el('select', {});
  function updateLists(value = target.value) {
    target.replaceChildren(
      el('option', { value: '' }, 'Library only'),
      ...lists().map((l) => el('option', { value: l.id }, l.name)),
    );
    if (lists().some((l) => l.id === value)) target.value = value;
  }
  const playlist = block(
    'stack',
    el('label', {}, 'Add to playlist', target),
    btn('+ New playlist', () => createList(index?.title || '', updateLists)),
  );
  let quick = false,
    reviewedSubmit = null,
    requestedFormat = null;
  const defaults = text('small', '');
  let preset = localStorage.getItem('video-format') || '1080';
  destination.value = localStorage.getItem('download-destination') || 'library';
  function summary() {
    defaults.textContent =
      (preset === 'exact1080'
        ? '1080p only'
        : Number(preset)
          ? 'MP4 up to ' + preset + 'p'
          : preset.toUpperCase()) +
      ' saved default · Direct files keep original format · ' +
      (destination.value === 'folder'
        ? selectedFolder.textContent || 'Selected folder'
        : 'Offline library');
  }
  function chooseFolder() {
    summary();
    playlist.hidden = destination.value === 'folder';
    folder.hidden = selectedFolder.hidden = !playlist.hidden;
  }
  destination.onchange = chooseFolder;
  chooseFolder();
  function showError(message) {
    warning.textContent = message;
  }
  function resetReview() {
    quick = false;
    waiting = false;
    api.cancelPreview();
    selected = [];
    reviewedSubmit = null;
    requestedFormat = null;
    reviewing = [];
    inspect.textContent = 'Check links';
    review.replaceChildren();
    showError('');
  }
  function clearIndex() {
    resetReview();
    index = null;
    offset = 0;
    collection.hidden = true;
    collection.replaceChildren();
    target.value = '';
  }
  url.oninput = clearIndex;
  wifi.onchange = () => api.wifi(wifi.checked);
  function checkLinks(entries, immediately = false, lookup = false) {
    note('');
    const choice = lookup && selected.length === 1 ? selected[0].format() : null;
    resetReview();
    requestedFormat = choice;
    quick = immediately;
    reviewing = entries;
    const input = entries.length ? entries.map((x) => x.link).join('\n') : url.value.trim();
    const probe = lookup && api.checkFormats && !input.includes('\n');
    const problem = probe ? api.checkFormats(input) : api.preview(input);
    if (problem) return showError(problem);
    waiting = true;
    inspect.textContent = 'Cancel check';
    review.append(
      block(
        'row',
        text('small', probe ? 'Checking the source for available formats…' : 'Preparing choices…'),
        btn('Cancel', resetReview),
      ),
    );
    if (entries.length || lookup) review.scrollIntoView({ block: 'start' });
  }
  const inspect = btn('Check links', () => {
    if (waiting) return resetReview();
    if (index) clearIndex();
    checkLinks([], false, true);
  });
  function prepare(immediately) {
    if (waiting) return;
    if (reviewedSubmit) {
      if (immediately) reviewedSubmit.click();
      else review.scrollIntoView({ block: 'start' });
      return;
    }
    const raw = url.value.trim();
    if (!raw) return showError('Paste a public link first.');
    if (raw.includes('\n') || /https:\/\/(?:[\w-]+\.)*(?:youtube\.com|youtu\.be)\/playlist\?/i.test(raw))
      return load();
    clearIndex();
    checkLinks([], immediately);
  }
  function load() {
    clearIndex();
    const problem = api.collection(url.value.trim());
    if (problem) return showError(problem);
    waiting = true;
    inspect.textContent = 'Cancel check';
    review.append(text('small', 'Reading playlist…'));
  }
  const picker = el('input', {
    type: 'file',
    hidden: true,
    accept: 'text/plain,.txt,.m3u,.m3u8,.pls,audio/x-mpegurl,audio/x-scpls',
  });
  picker.onchange = async () => {
    const file = picker.files[0];
    if (!file) return;
    picker.value = '';
    clearIndex();
    if (file.size > 332000 || !/\.(m3u8?|pls|txt)$/i.test(file.name))
      return showError('Choose a small M3U, PLS or TXT playlist.');
    try {
      const body = await file.text();
      if (body.length > url.maxLength || body.includes('\0'))
        return showError('Choose a shorter UTF-8 playlist.');
      url.value = body;
      showError('');
      url.focus();
    } catch {
      showError('Unable to read that playlist file.');
    }
  };
  form.append(
    el('label', {}, 'Public HTTPS links or playlist', url),
    text(
      'small',
      'Public videos including YouTube and Shorts are experimental. Only download with permission. Review playlists or up to 200 links ten at a time.',
    ),
    defaults,
    block(
      'row',
      btn('Download', () => prepare(true), 'primary'),
      btn('Options', () => prepare(false)),
    ),
    picker,
    block(
      'row',
      el('label', { className: 'row net-toggle' }, wifi, 'Wi-Fi only'),
      btn('Open list file', () => picker.click()),
    ),
    block('row', btn('Load playlist', load), inspect),
    warning,
  );
  function showPage(start) {
    resetReview();
    offset = start;
    collection.hidden = false;
    const items = index.items,
      page = items.slice(start, start + 10),
      end = start + page.length;
    const prev = btn('Previous', () => showPage(start - 10));
    const next = btn('Next 10', () => showPage(end));
    prev.disabled = !start;
    next.disabled = end === items.length;
    const count = text(
      'small',
      start +
        1 +
        '–' +
        end +
        ' of ' +
        items.length +
        (index.skipped ? ' · ' + index.skipped + ' skipped' : '') +
        (index.capped ? ' · first 200 only' : ''),
    );
    const checkPage = btn('Check selected', () => checkLinks(page.filter((x) => x.checked)), 'primary');
    const toggle = btn('Clear page', () => {
      const all = page.every((x) => x.checked);
      for (const item of page) item.checked = !all;
      showPage(start);
    });
    function update() {
      const n = page.filter((x) => x.checked).length;
      checkPage.disabled = !n;
      checkPage.textContent = 'Check selected (' + n + ')';
      toggle.textContent = n === page.length ? 'Clear page' : 'Select page';
    }
    const rows = page.map((item, i) => {
      item.checked ??= true;
      const box = el('input', { type: 'checkbox', checked: item.checked });
      box.onchange = () => {
        resetReview();
        item.checked = box.checked;
        update();
      };
      return el(
        'label',
        { className: 'row net-toggle' },
        box,
        block(
          'grow',
          text('strong', start + i + 1 + ' · ' + (item.title || item.host)),
          text('small', item.host + (item.submitted ? ' · Submitted' : '')),
        ),
      );
    });
    update();
    collection.replaceChildren(
      text('h2', index.title || 'Playlist'),
      count,
      block('row', prev, next),
      ...rows,
      block('row', toggle, checkPage),
    );
    collection.scrollIntoView({ block: 'start' });
  }
  function receiveReview(result) {
    waiting = false;
    if (Array.isArray(result)) return present(result);
    resetReview();
    if (result.error) return showError(result.error);
    index = result;
    showPage(0);
  }
  function present(rows) {
    waiting = false;
    inspect.textContent = 'Check again';
    review.replaceChildren();
    const error = el('small', { className: 'net-warning' });
    const pages = [];
    for (const [i, row] of rows.entries()) {
      const item = reviewing[i];
      const title = (row.title || item?.title || i + 1) + ' · ' + row.host;
      if (row.error || !row.choices?.length) {
        review.append(
          block('box', text('strong', title), text('small', row.error || 'No supported file.')),
        );
        continue;
      }
      const check = el('input', { type: 'checkbox', checked: true });
      const variants = el(
        'select',
        { ariaLabel: 'Format for ' + title },
        row.choices.map((o, n) =>
          el(
            'option',
            { value: n },
            o.sourceQuality
              ? o.quality + ' · ' + o.sourceQuality
              : [o.quality, o.type, o.size > 0 ? sizes(o.size) : 'Unknown size'].join(' · '),
          ),
        ),
      );
      const checkedSource = !!row.choices[0].sourceQuality;
      const wanted = item?.format || requestedFormat || preset;
      const saved = row.choices.findIndex((o) => o.engine === wanted);
      if (checkedSource && saved < 0) {
        variants.append(
          el('option', { value: '', disabled: true, selected: true }, 'Choose an available format'),
        );
      }
      if (saved >= 0) variants.selectedIndex = saved;
      const name = text('small', '');
      const output = el('select', {});
      check.onchange = () => (error.textContent = '');
      const details = () => {
        error.textContent = '';
        const variant = row.choices[variants.selectedIndex];
        if (!variant) {
          check.checked = false;
          check.disabled = true;
          name.textContent =
            (wanted === 'exact1080' ? '1080p only' : 'Selected format') +
            ' unavailable. Pick a different format to continue.';
          output.hidden = true;
          return;
        }
        if (variant.duplicate) {
          check.checked = false;
          check.disabled = true;
        } else if (check.disabled) {
          check.checked = true;
          check.disabled = false;
        }
        if (item && variant.engine) item.format = variant.engine;
        name.textContent =
          (variant.duplicate
            ? 'Already in Downloads · Choose another format or remove the old task. '
            : '') +
          (checkedSource
            ? 'Source · ' +
              variant.sourceQuality +
              (variant.sourceBytes > 0
                ? ' · about ' + sizes(variant.sourceBytes) + ' before conversion'
                : ' · size unknown')
            : variant.name) +
          (variant.host && variant.host !== row.host ? ' · ' + variant.host : '');
        output.replaceChildren(el('option', { value: 'original' }, 'Original file'));
        if (!variant.engine && /\.(mp4|m4v|mov|mkv|m4a)$/i.test(variant.name)) {
          output.append(el('option', { value: 'audio' }, 'Extract AAC audio to M4A'));
          if (!/\.m4a$/i.test(variant.name))
            output.append(el('option', { value: 'mp4' }, 'Repack H.264 + AAC as MP4'));
        }
        output.hidden = output.options.length === 1;
      };
      if (row.choices[0].engine) pages.push({ variants, choices: row.choices, details });
      variants.onchange = details;
      details();
      review.append(
        block(
          'box stack',
          el('label', { className: 'row net-toggle' }, check, text('strong', title)),
          name,
          variants,
          rows.length === 1 && !index && row.choices[0].engine && api.checkFormats
            ? btn(checkedSource ? 'Refresh qualities' : 'Check available quality', () =>
                checkLinks([], false, true),
              )
            : null,
          output,
        ),
      );
      selected.push({
        item,
        format: () => row.choices[variants.selectedIndex]?.engine || wanted,
        choice: () =>
          check.checked
            ? {
                token: row.choices[variants.selectedIndex].token,
                mode: output.value,
                toFolder: destination.value === 'folder',
              }
            : null,
      });
    }
    if (!selected.length) {
      review.scrollIntoView({ block: 'start' });
      return;
    }
    if (pages.length > 1) {
      const formats = el(
        'select',
        {
          onchange: () => {
            if (!formats.value) return;
            for (const page of pages) {
              const i = page.choices.findIndex((c) => c.engine === formats.value);
              if (i >= 0) {
                page.variants.selectedIndex = i;
                page.details();
              }
            }
          },
        },
        el('option', { value: '' }, 'Keep individual choices'),
        ...pages[0].choices.map((c) => el('option', { value: c.engine }, c.quality)),
      );
      review.prepend(el('label', {}, 'Set format for all ' + pages.length + ' video pages', formats));
    }
    if (
      rows.some(
        (r) =>
          r.choices?.length &&
          !r.choices[0].name.match(/\.(mp3|mp4|m4a|wav|ogg|opus|webm|flac|mkv|mov|aac|m4v)$/i),
      )
    ) {
      destination.value = 'folder';
      chooseFolder();
    }
    updateLists();
    let submit;
    review.append(
      block(
        'box stack',
        el('label', {}, 'Save to', destination),
        folder,
        selectedFolder,
        playlist,
        text(
          'small',
          pages.length
            ? rows[0].choices?.[0]?.sourceQuality
              ? 'Source formats can change. Only save files you have permission to download.'
              : 'Formats are requests. Up to 1080p allows lower quality. Choose 1080p only to stop if unavailable. Only save files you have permission to download.'
            : 'Only save files you have permission to download. Conversion requires compatible source tracks.',
        ),
        error,
        (submit = btn(
          'Download selected',
          () => {
            const chosen = selected
              .map(({ item, choice }) => ({ item, file: choice() }))
              .filter((x) => x.file);
            const batch = chosen.map((x) => x.file);
            if (!batch.length) {
              error.textContent = 'Select at least one file.';
              return;
            }
            if (destination.value === 'library' && target.value)
              for (const file of batch) file.listId = target.value;
            const problem = api.enqueue(JSON.stringify(batch));
            if (problem) {
              error.textContent = problem;
              return;
            }
            const engine = selected.find((x) => x.choice() && x.format())?.format();
            if (engine) localStorage.setItem('video-format', (preset = engine));
            localStorage.setItem('download-destination', destination.value);
            summary();
            if (index) {
              for (const { item } of chosen) {
                item.checked = false;
                item.submitted = true;
              }
              showPage(offset);
            } else {
              clearIndex();
              url.value = '';
            }
            note('Added to Downloads.');
            tick();
          },
          'primary',
        )),
      ),
    );
    reviewedSubmit = submit;
    if (!quick) review.scrollIntoView({ block: 'start' });
    if (quick && rows.length === 1 && selected[0].choice()) submit.click();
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
  function changeFormat(j) {
    if (waiting) return note('Finish or cancel the current link check first.');
    const label = text('strong', j.name);
    const list = j.listId && lists().find((l) => l.id === j.listId);
    const details = text('small', j.quality + ' · ' + j.destination + (list ? ' / ' + list.name : ''));
    const contents = block('stack');
    const error = el('small', { className: 'net-warning', role: 'alert' });
    modal(text('h2', 'Change format'), label, details, contents, error);
    let poll;
    function check() {
      error.textContent = '';
      contents.replaceChildren(text('p', 'Checking available formats…'));
      const problem = api.checkRetry(j.id);
      if (problem) {
        contents.replaceChildren();
        error.textContent = problem;
        return;
      }
      poll = setInterval(() => {
        if (!dialog.open || !dialog.contains(contents)) return;
        const raw = api.retryResult();
        if (!raw) return;
        clearInterval(poll);
        const result = JSON.parse(raw);
        const choices = result.choices || [];
        if (result.title) label.textContent = result.title;
        if (!choices.some((o) => !o.duplicate)) {
          contents.replaceChildren(
            text('p', result.error || 'No other formats are available outside your download history.'),
            btn('Check again', check),
          );
          return;
        }
        const select = el(
          'select',
          {},
          el('option', { value: '', selected: true, disabled: true }, 'Choose a different format'),
          choices.map((o) =>
            el(
              'option',
              { value: o.engine, disabled: !!o.duplicate },
              o.quality + ' · ' + o.sourceQuality + (o.duplicate ? ' · Already in Downloads' : ''),
            ),
          ),
        );
        const info = text('small', '');
        const retry = btn(
          'Retry with this format',
          () => {
            const problem = api.retryAs(j.id, select.value);
            if (problem) {
              error.textContent = problem;
              return;
            }
            dialog.close();
            note('Queued with the new format. Your saved default is unchanged.');
            last = '';
            tick();
          },
          'primary',
        );
        retry.disabled = true;
        select.onchange = () => {
          error.textContent = '';
          const option = choices.find((o) => o.engine === select.value && !o.duplicate);
          retry.disabled = !option;
          info.textContent = option
            ? 'Source · ' + option.sourceQuality +
              (option.sourceBytes > 0 ? ' · about ' + sizes(option.sourceBytes) : ' · size unknown')
            : '';
        };
        contents.replaceChildren(
          el('label', {}, 'New format', select),
          info,
          text('small', 'Restart this task from the beginning. Keep its destination and saved default.'),
          retry,
        );
      }, 400);
    }
    dialog.addEventListener('close', () => {
      clearInterval(poll);
      api.cancelRetry();
    }, { once: true });
    check();
  }
  function task(j) {
    const controls = block('row');
    const running = ['running', 'queued'].includes(j.state);
    const transferring = j.state === 'running' && j.transferring !== false && !j.saving;
    const size = j.outputBytes || j.size;
    const listName = j.listId && lists().find((l) => l.id === j.listId)?.name;
    const stats = [
      listName ? j.destination + ' / ' + listName : j.destination,
      ...(j.engine && j.quality ? [j.quality] : []),
      ...(j.resolution ? ['Source ' + j.resolution] : []),
    ];
    if (j.state === 'done' || j.state === 'ready') stats.push(sizes(size));
    else if (transferring || (!j.engine && j.bytes && !running))
      stats.push(sizes(j.bytes || 0) + ' / ' + (size > 0 ? sizes(size) : 'unknown'));
    if (transferring && j.speed > 0) {
      stats.push(sizes(j.speed) + '/s');
      if (j.size > j.bytes)
        stats.push(duration(Math.max(1, Math.ceil((j.size - j.bytes) / j.speed))) + ' left');
    }
    if (running && !j.saving) controls.append(btn('Pause', () => action(j, 'pause')));
    if (['failed', 'paused'].includes(j.state)) {
      controls.append(
        btn(j.engine ? 'Retry from start' : j.bytes ? 'Resume' : 'Retry', () => action(j, 'resume')),
      );
      if (j.canChangeFormat && api.checkRetry)
        controls.append(btn('Change format', () => changeFormat(j)));
      if (j.bytes && !j.engine) controls.append(btn('Restart', () => action(j, 'restart')));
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
    if (transferring && j.size > 0) {
      progress.max = j.size;
      progress.value = j.bytes || 0;
    }
    const label = failed.get(j.id) || (importing === j.id ? 'Adding to library…' : j.message || j.state);
    return block(
      'box stack',
      text('strong', j.name),
      text('small', stats.join(' · ')),
      running || importing === j.id ? progress : null,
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
      const added = await add(blob, j.name, j.listId);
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
      if (result) receiveReview(JSON.parse(result));
    }
    const raw = api.jobs();
    if (!raw || raw === last) return;
    last = raw;
    const state = JSON.parse(raw);
    wifi.checked = state.wifi;
    selectedFolder.textContent = state.folder || 'No folder chosen';
    summary();
    jobs = state.jobs;
    const next = jobs.find((j) => j.state === 'ready' && !failed.has(j.id));
    if (next && !importing) finish(next);
    status.textContent =
      jobs.filter((j) => ['queued', 'running'].includes(j.state) || j.id === importing).length +
      ' active · ' +
      jobs.length +
      ' total';
    drawHistory();
  }
  function receive() {
    const incoming = api.shared();
    if (incoming == null) return;
    if (incoming) {
      clearIndex();
      url.value = /^\s*(?:#EXT|\[playlist\])/im.test(incoming)
        ? incoming
        : (incoming.match(/https:\/\/[^\s<>"']+/gi) || [incoming]).join('\n');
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
      updateLists();
      $('content').append(
        form,
        collection,
        review,
        block('row', text('h2', 'Queue & history'), status),
        filters,
        history,
      );
      last = '';
      tick();
    },
  };
}
