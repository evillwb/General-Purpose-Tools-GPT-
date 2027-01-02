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
  mangaButton,
}) {
  const api = window.HubDownloads;
  if (!api) return null;
  const tab = el('button', { id: 'internet' }, 'Downloads');
  document.querySelector('nav').append(tab);
  document.querySelector('nav').classList.add('with-downloads');
  const form = block('stack box net-form');
  const url = el('textarea', {
    rows: 2,
    placeholder: 'Paste a link or a list of links',
    spellcheck: false,
    autocomplete: 'off',
    maxLength: 83000,
  });
  const wifi = el('input', { type: 'checkbox' });
  const review = block('stack net-review');
  const checking = el('small', { role: 'status' });
  const checkedBar = el('progress', { ariaLabel: 'Links checked' });
  const finishCheck = btn('Review checked', () => {
    api.finishPreview();
    tick();
  });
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
        [j.name, j.videoTitle, j.pendingName, j.destination, j.quality, lists().find((l) => l.id === j.listId)?.name]
          .join(' ')
          .toLowerCase()
          .includes(term)
      );
    });
    retryVisible.jobs = shown.filter((job) => job.state === 'failed').slice(0, 10);
    retryVisible.hidden = retryVisible.jobs.length < 2;
    retryVisible.textContent = 'Retry failed (' + retryVisible.jobs.length + ')';
    const group = (j) => ({ running: 0, queued: 1, scheduled: 2 })[j.state] ?? 3;
    shown.sort(
      (a, b) =>
        group(a) - group(b) ||
        (group(a) === 1 ? 0 : group(a) === 2 ? a.startAt - b.startAt : b.created - a.created),
    );
    history.replaceChildren(...shown.map(task));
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
  let chaptersOnly = false;
  let quick = false,
    reviewedSubmit = null,
    requestedFormat = null,
    changedDefaults = false;
  const defaults = block('row net-defaults');
  const presets = [
    ['1080', 'MP4 up to 1080p'],
    ['exact1080', '1080p only'],
    ['720', 'MP4 up to 720p'],
    ['480', 'MP4 up to 480p'],
    ['360', 'MP4 up to 360p'],
    ['1440', 'MP4 up to 1440p'],
    ['2160', 'MP4 up to 2160p'],
    ['original', 'Original'],
    ['mp3', 'MP3'],
    ['m4a', 'M4A'],
  ];
  const remember = el('input', {
    type: 'checkbox',
    checked: localStorage.getItem('remember-downloads') !== 'off',
    onchange: () => localStorage.setItem('remember-downloads', remember.checked ? 'on' : 'off'),
  });
  const prefWifi = el('input', { type: 'checkbox' });
  const prefFolder = btn('Choose folder', () => api.folder());
  const prefName = text('small', '');
  let preset = localStorage.getItem('video-format') || '1080';
  const savedDestination = () => localStorage.getItem('download-destination') || 'library';
  destination.value = savedDestination();
  function summary() {
    const format = presets.find(([id]) => id === preset)?.[1] || preset;
    const where =
      destination.value === 'folder'
        ? selectedFolder.textContent || 'Selected folder'
        : 'Offline library';
    defaults.replaceChildren(text('span', format), text('span', where));
    prefName.textContent = selectedFolder.textContent;
  }
  function speed() {
    const control = el(
      'select',
      { onchange: () => localStorage.setItem('hub-rate', control.value) },
      ...[0, 256, 512, 1024, 2048, 4096, 8192, 16384].map((n) =>
        el('option', { value: String(n) }, n ? n + ' KiB/s' : 'Unlimited'),
      ),
    );
    control.value = localStorage.getItem('hub-rate') || '0';
    return el('label', {}, 'Speed limit', control);
  }
  function advanced() {
    function pref(key, label, choices, initial) {
      const input = el(
        'select',
        {
          onchange: () => {
            localStorage.setItem('net-' + key, input.value);
            for (const other of document.querySelectorAll('[data-preference="' + key + '"]'))
              other.value = input.value;
          },
        },
        ...Object.entries(choices).map(([value, title]) => el('option', { value }, title)),
      );
      input.dataset.preference = key;
      input.value = localStorage.getItem('net-' + key) || initial;
      return el('label', {}, label, input);
    }
    return el(
      'details',
      {},
      el('summary', {}, 'Smart size, captions and engine'),
      block(
        'stack',
        pref(
          'fit',
          'Smart video size per file',
          {
            0: 'No limit',
            25: '25 MB',
            50: '50 MB',
            100: '100 MB',
            250: '250 MB',
            500: '500 MB',
            1024: '1 GB',
            2048: '2 GB',
          },
          '0',
        ),
        pref(
          'caption',
          'Embed available MP4 subtitles',
          {
            off: 'Off',
            en: 'English',
            zh: 'Chinese',
            ja: 'Japanese',
            ko: 'Korean',
            ms: 'Malay',
            es: 'Spanish',
            fr: 'French',
            de: 'German',
            id: 'Indonesian',
          },
          'off',
        ),
        pref(
          'parallel',
          'Segmented downloads',
          { on: 'Parallel · up to 4', off: 'Single connection' },
          'on',
        ),
        pref(
          'updates',
          'Video engine',
          { off: 'Use bundled yt-dlp', on: 'Auto-update from PyPI' },
          'off',
        ),
        text(
          'small',
          'For video sites only. Smart size skips unknown sizes. Speed limits use one stream. Auto-update installs separate yt-dlp code from PyPI, checked daily at download time. Turn it off to return to the bundled engine.',
        ),
      ),
    );
  }
  function settings() {
    const format = el(
      'select',
      {
        onchange: () => {
          changedDefaults = true;
          localStorage.setItem('video-format', (preset = format.value));
          summary();
        },
      },
      presets.map(([value, label]) => el('option', { value, selected: value === preset }, label)),
    );
    const save = destination.cloneNode(true);
    save.value = savedDestination();
    const location = block('row', prefFolder, prefName);
    location.hidden = save.value !== 'folder';
    save.onchange = () => {
      changedDefaults = true;
      localStorage.setItem('download-destination', save.value);
      location.hidden = save.value !== 'folder';
      if (!reviewedSubmit) {
        destination.value = save.value;
        chooseFolder();
      }
    };
    prefWifi.checked = wifi.checked;
    prefWifi.onchange = () => api.wifi((wifi.checked = prefWifi.checked));
    return block(
      'stack hub-preferences',
      text('h3', 'Downloads'),
      speed(),
      advanced(),
      el('label', {}, 'Default video format', format),
      el('label', {}, 'Default destination', save),
      location,
      el('label', { className: 'row net-toggle' }, remember, 'Remember last format and destination'),
      el('label', { className: 'row net-toggle' }, prefWifi, 'Wi-Fi only'),
      text(
        'small',
        'Defaults apply to new reviews. Direct files keep their original format. Wi-Fi only also applies to app updates.',
      ),
    );
  }
  function chooseFolder() {
    summary();
    playlist.hidden = chaptersOnly || destination.value === 'folder';
    folder.hidden = selectedFolder.hidden = destination.value !== 'folder';
  }
  destination.onchange = chooseFolder;
  chooseFolder();
  function showError(message) {
    warning.textContent = message;
  }
  function resetReview() {
    chaptersOnly = false;
    quick = false;
    changedDefaults = false;
    if (reviewedSubmit && destination.value !== savedDestination()) {
      destination.value = savedDestination();
      chooseFolder();
    }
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
  function cleanShare() {
    const value = url.value.trim();
    if (/^#EXT|^\[playlist\]/im.test(value)) return;
    const links = value.match(/https:\/\/[^\s<>"'，。！？、]+/gi);
    if (links?.length === 1 && /\s/.test(value)) url.value = links[0];
  }
  url.oninput = clearIndex;
  wifi.onchange = () => api.wifi(wifi.checked);
  function checkLinks(entries, immediately = false, lookup = false, chapter = false) {
    note('');
    const choice = !entries.length && lookup && selected.length === 1 ? selected[0].format() : null;
    const previousDestination = destination.value;
    resetReview();
    if (choice) {
      destination.value = previousDestination;
      chooseFolder();
    }
    requestedFormat = choice;
    quick = immediately;
    reviewing = entries;
    cleanShare();
    const input = entries.length ? entries.map((x) => x.link).join('\n') : url.value.trim();
    const probe = lookup && api.checkFormats;
    const problem = chapter ? api.chapters(input) : probe ? api.checkFormats(input) : api.preview(input);
    if (problem) return showError(problem);
    waiting = true;
    inspect.textContent = 'Cancel check';
    checking.textContent = probe ? 'Checking available formats…' : 'Preparing choices…';
    checkedBar.removeAttribute('value');
    finishCheck.hidden = true;
    review.append(
      block('box stack', checking, checkedBar, block('row', btn('Cancel', resetReview), finishCheck)),
    );
    if (entries.length || lookup) review.scrollIntoView({ block: 'start' });
  }
  const inspect = btn('Check links', () => {
    if (waiting) return resetReview();
    if (index) return checkPageFormats();
    cleanShare();
    const raw = url.value.trim();
    if (
      raw.split('\n').length > 10 ||
      /^(?:#EXT|\[playlist\])/im.test(raw) ||
      /https:\/\/(?:[\w-]+\.)*(?:youtube\.com|youtu\.be)\/playlist\?/i.test(raw)
    )
      return load();
    checkLinks([], false, true);
  });
  function prepare(immediately) {
    if (waiting) return;
    if (reviewedSubmit) {
      if (immediately) reviewedSubmit.click();
      else review.scrollIntoView({ block: 'start' });
      return;
    }
    if (index) {
      collection.scrollIntoView({ block: 'start' });
      return;
    }
    cleanShare();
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
    defaults,
    block(
      'row net-primary',
      btn('Download', () => prepare(true), 'primary'),
      btn('Options', () => prepare(false)),
    ),
    picker,
    block(
      'row',
      el('label', { className: 'row net-toggle' }, wifi, 'Wi-Fi only'),
      btn('Open list file', () => picker.click()),
    ),
    block('row net-secondary', btn('Load playlist', load), inspect),
    advanced(),
    api.chapters
      ? el(
          'details',
          {},
          el('summary', {}, 'Manga downloader · CBZ'),
          text(
            'p',
            'Paste up to ten HTTPS chapter links above, one per line. Choose Offline library to read here or save to a folder. For MangaFire use /read/ links. Script-only readers, verification and login are unsupported.',
          ),
          btn('Review chapters', () => {
            if (!waiting) {
              clearIndex();
              checkLinks([], false, false, true);
            }
          }),
        )
      : null,
    text(
      'small',
      'Public videos including YouTube, xHamster, Vimeo and Dailymotion. Review ten links at a time. Only download with permission.',
    ),
    warning,
  );
  function checkPageFormats() {
    const entries = index.items.slice(offset, offset + 10).filter((x) => x.checked);
    if (!entries.length) return showError('Select at least one link on this page.');
    checkLinks(entries, false, true);
  }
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
    const quality = btn('Check qualities', checkPageFormats);
    quality.hidden = !api.checkFormats;
    const toggle = btn('Clear page', () => {
      const all = page.every((x) => x.checked);
      for (const item of page) item.checked = !all;
      showPage(start);
    });
    function update() {
      const n = page.filter((x) => x.checked).length;
      checkPage.disabled = quality.disabled = !n;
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
      block('row', prev, next, toggle),
      ...rows,
      block('row', checkPage, quality),
      quality.hidden
        ? null
        : text('small', 'Check qualities looks up available formats and sizes for the selected links.'),
    );
    collection.scrollIntoView({ block: 'start' });
  }
  function receiveReview(result) {
    if (result.checked != null && result.total) {
      checking.textContent = result.checked + ' of ' + result.total + ' links checked';
      checkedBar.max = result.total;
      checkedBar.value = result.checked;
      finishCheck.hidden = !reviewing.length || !api.finishPreview;
      return;
    }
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
    const totals = el('small', { className: 'net-totals', role: 'status' });
    const skipped = reviewing.length - rows.length;
    let common;
    function refreshTotal() {
      const chosen = selected.filter((entry) => entry.choice());
      const values = chosen.map((entry) => entry.bytes());
      const known = values.filter((n) => n > 0);
      const size = known.reduce((sum, n) => sum + n, 0);
      const unknown = chosen.length - known.length;
      totals.textContent = [
        chosen.length + ' of ' + rows.length + ' selected',
        size ? 'About ' + sizes(size) + ' before conversion' : '',
        unknown ? unknown + ' with unknown size' : '',
        skipped > 0 ? skipped + ' unchecked on this page' : '',
      ]
        .filter(Boolean)
        .join(' · ');
    }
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
      let optedIn = true;
      check.onchange = () => {
        optedIn = check.checked;
        error.textContent = '';
        refreshTotal();
      };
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
          check.checked = optedIn;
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
      variants.onchange = () => {
        if (common && row.choices[0].engine) common.value = '';
        details();
        refreshTotal();
      };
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
        format: () => row.choices[variants.selectedIndex]?.engine || '',
        bytes: () => {
          const o = row.choices[variants.selectedIndex];
          return o?.sourceBytes || o?.size || 0;
        },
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
    if (rows.length > 1 || skipped > 0) {
      refreshTotal();
      review.prepend(totals);
    }
    if (!selected.length) {
      review.scrollIntoView({ block: 'start' });
      return;
    }
    if (pages.length > 1) {
      const shared = pages[0].choices.filter((choice) =>
        pages.every((page) => page.choices.some((o) => o.engine === choice.engine && !o.duplicate)),
      );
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
            refreshTotal();
          },
        },
        el('option', { value: '' }, 'Keep individual choices'),
        ...shared.map((c) => el('option', { value: c.engine }, c.quality)),
      );
      common = formats;
      review.prepend(
        shared.length
          ? el('label', {}, 'Set format for all ' + pages.length + ' video pages', formats)
          : text('small', 'No common format is available. Choose a format for each video.'),
      );
    }
    chaptersOnly = rows.some((r) => r.choices?.some((c) => c.comic || /\.cbz$/i.test(c.name)));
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
    const later = el('input', { type: 'datetime-local' });
    review.append(
      block(
        'box stack',
        el('label', {}, 'Save to', destination),
        block('row', speed(), el('label', {}, 'Start after (optional)', later)),
        text('small', 'Android may delay a scheduled start. Reopen Hub after restarting the phone.'),
        folder,
        selectedFolder,
        playlist,
        text(
          'small',
          pages.length
            ? pages.some((page) => page.choices[0].sourceQuality)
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
            if (!chaptersOnly && destination.value === 'library' && target.value)
              for (const file of batch) file.listId = target.value;
            if (later.value) {
              const at = new Date(later.value).getTime();
              if (!(at > Date.now() && at <= Date.now() + 30 * 86400000)) {
                error.textContent = 'Choose a future time within 30 days.';
                return;
              }
              for (const file of batch) file.startAt = at;
            }
            for (const file of batch)
              if (+localStorage.getItem('hub-rate')) file.rate = +localStorage.getItem('hub-rate');
            for (const file of batch) {
              const get = (k) => localStorage.getItem('net-' + k);
              if (+get('fit')) file.fit = +get('fit');
              if (get('caption') && get('caption') !== 'off') file.caption = get('caption');
              if (get('parallel') === 'off') file.parallel = false;
              if (get('updates') === 'on') file.updates = true;
            }
            const problem = api.enqueue(JSON.stringify(batch));
            if (problem) {
              error.textContent = problem;
              error.scrollIntoView({ block: 'center' });
              return;
            }
            if (remember.checked && !changedDefaults) {
              const formats = new Set(
                selected.filter((x) => x.choice() && x.format()).map((x) => x.format()),
              );
              if (formats.size === 1) localStorage.setItem('video-format', (preset = [...formats][0]));
              localStorage.setItem('download-destination', destination.value);
            } else {
              destination.value = localStorage.getItem('download-destination') || 'library';
              chooseFolder();
            }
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
    if (rows.some((r) => r.choices?.[0]?.comic)) {
      review.prepend(
        text(
          'small',
          'CBZ · Choose Offline library to read in Hub, or Selected folder for a file. Up to 500 pages and 512 MiB per chapter. Only save chapters you have permission to download.',
        ),
      );
      review.scrollIntoView({ block: 'start' });
    } else if (quick && rows.length === 1 && selected[0].choice()) submit.click();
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
            ? 'Source · ' +
              option.sourceQuality +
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
    dialog.addEventListener(
      'close',
      () => {
        clearInterval(poll);
        api.cancelRetry();
      },
      { once: true },
    );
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
    if (j.rate) stats.push(j.rate + ' KiB/s limit');
    if (j.state === 'done' && /\.cbz$/i.test(j.name)) controls.append(mangaButton());
    if (j.state === 'scheduled') {
      stats.push(new Date(j.startAt).toLocaleString());
      controls.append(btn('Start now', () => action(j, 'now')));
    }
    if (j.state === 'queued' && jobs.find((x) => x.state === 'queued')?.id !== j.id)
      controls.append(btn('Run next', () => action(j, 'next')));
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
      text('strong', j.videoTitle || j.name),
      j.videoTitle ? text('small', 'File · ' + (j.pendingName || j.name)) : null,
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
    prefWifi.checked = wifi.checked = state.wifi;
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
    cleanShare();
    go('internet');
  }
  return {
    settings,
    chapter(link) {
      clearIndex();
      url.value = link;
      checkLinks([], false, false, true);
    },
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
        mangaButton(),
        form,
        collection,
        review,
        text(
          'small',
          'Public posts · YouTube, Bilibili, Facebook, Instagram, X, TikTok, Douyin 抖音, Pornhub, xHamster and more. MissAV needs a public stream. Sign-in and protected players are unsupported.',
        ),
        block('row net-queue', text('h2', 'Queue & history'), status),
        filters,
        history,
      );
      last = '';
      tick();
    },
  };
}
