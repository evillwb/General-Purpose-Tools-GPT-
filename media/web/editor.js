// Local file previews stay in the bundled WebView. Android handles codecs and document grants.
export function editor({ $, el, block, btn, text, sizes, read, go, visible }) {
  const api = window.HubEditor;
  if (!api) return null;
  document.querySelector('nav').append(el('button', { id: 'studio' }, 'Media editor'));
  const panel = block('stack studio');
  const file = el('input', { type: 'file', accept: 'video/*,audio/*', hidden: true });
  const choose = btn('Choose file', () => file.click(), 'primary');
  const message = text('small', '');
  message.setAttribute('role', 'status');
  const heading = text('strong', '');
  const detail = text('small', '');
  const info = block('grow', heading, detail);
  const content = block('stack');
  const preview = el('video', { controls: true, playsInline: true, preload: 'metadata', hidden: true });
  const source = block('box stack studio-source', block('row', info, file, choose), preview);
  panel.append(source, message, content);
  let blobUrl = '',
    copying = false,
    originalBytes = 0,
    last = '',
    playbackStart = 0,
    repeatClip = false,
    playbackEnd = null,
    controls,
    preferred;
  function idle() {
    heading.textContent = 'Choose audio or video';
    detail.textContent =
      preferred === 'gif'
        ? 'Choose a video to make a GIF or animated WebP.'
        : preferred === 'normalize'
          ? 'Choose audio or video to level the sound and save a WAV.'
          : 'Trim, compress, create loops or normalize sound. You can also use Edit on a library track.';
    choose.textContent = 'Choose file';
    preview.pause();
    preview.hidden = true;
    preview.removeAttribute('src');
    preview.load();
    if (blobUrl) URL.revokeObjectURL(blobUrl);
    blobUrl = '';
    controls = null;
    content.replaceChildren();
  }
  function selection(blob, name) {
    heading.textContent = name;
    originalBytes = blob.size;
    detail.textContent = sizes(blob.size);
    choose.textContent = 'Change';
    blobUrl = URL.createObjectURL(blob);
    preview.src = blobUrl;
    playbackEnd = null;
  }
  file.onchange = () => {
    const f = file.files[0];
    if (!f) return;
    file.value = '';
    idle();
    if (!api.inspect(f.name, false)) {
      message.textContent = 'Could not open that file. Choose it again.';
      return;
    }
    selection(f, f.name);
    poll(true);
  };
  async function library(song) {
    go('studio');
    const status = JSON.parse(api.status());
    if (copying || !['idle', 'ready', 'done'].includes(status.state)) {
      message.textContent = 'Finish the current task first.';
      return;
    }
    if (status.state === 'done' && !status.share && !confirm('Discard the unsaved export?')) return;
    copying = true;
    choose.disabled = true;
    idle();
    let canceled = false;
    const cancel = btn(
      'Cancel preparation',
      () => {
        canceled = true;
      },
      'bad',
    );
    content.append(cancel);
    try {
      const blob = await read('bodies', song.id);
      if (!blob || !api.begin(blob.size)) throw Error('Free space for a working copy and try again.');
      for (let pos = 0; pos < blob.size; pos += 262144) {
        const bytes = new Uint8Array(await blob.slice(pos, pos + 262144).arrayBuffer());
        if (canceled) {
          api.reset();
          message.textContent = 'Preparation canceled.';
          return;
        }
        let raw = '';
        for (let i = 0; i < bytes.length; i += 16384)
          raw += String.fromCharCode(...bytes.subarray(i, i + 16384));
        if (!api.append(btoa(raw))) throw Error('Could not prepare a working copy.');
        message.textContent =
          'Preparing file · ' + Math.round(((pos + bytes.length) / blob.size) * 100) + '%';
      }
      if (!api.inspect(song.name, true)) throw Error('Unable to open this track.');
      selection(blob, song.name);
    } catch (e) {
      api.reset();
      message.textContent = e.message;
      return;
    } finally {
      cancel.remove();
      copying = false;
      choose.disabled = false;
    }
    poll(true);
  }
  preview.ontimeupdate = () => {
    if (playbackEnd !== null && preview.currentTime >= playbackEnd) {
      if (repeatClip) {
        preview.currentTime = playbackStart;
        return;
      }
      preview.pause();
      playbackEnd = null;
    }
  };
  const clock = (ms) => {
    const s = Math.floor(ms / 1000);
    return (
      Math.floor(s / 60) +
      ':' +
      String(s % 60).padStart(2, '0') +
      '.' +
      String(ms % 1000).padStart(3, '0')
    );
  };
  function options(s) {
    const video = !!s.width;
    repeatClip = false;
    const repeat = el('input', { type: 'checkbox', onchange: () => (repeatClip = repeat.checked) });
    preview.onended = () => {
      if (repeatClip && playbackEnd !== null) {
        preview.currentTime = playbackStart;
        preview.play().catch(() => {});
      }
    };
    preview.hidden = false;
    preview.classList.toggle('sound', !video);
    detail.textContent += ['', clock(s.duration), video ? s.width + ' × ' + s.height : 'Audio'].join(
      ' · ',
    );
    const presets = video
      ? [
          ['trim', 'Trim · source resolution'],
          ['high', 'Compress · up to 1080p'],
          ['balanced', 'Compress · up to 720p'],
          ['small', 'Compress · up to 480p'],
          ['right', 'Rotate clockwise · 90°'],
          ['left', 'Rotate counterclockwise · 90°'],
          ['slow', 'Slow motion · 0.5×'],
          ['fast', 'Fast motion · 2×'],
          ['gif', 'Loop · GIF'],
          ['webp', 'Loop · animated WebP'],
        ]
      : [];
    if (s.audio) presets.push(['audio', video ? 'Extract audio · M4A' : 'Trim audio · M4A']);
    if (s.audio) presets.push(['normalize', 'Normalize audio · WAV']);
    const mode = el(
      'select',
      {},
      presets.map(([value, label]) => el('option', { value }, label)),
    );
    if (preferred && presets.some(([id]) => id === preferred)) mode.value = preferred;
    else if (preferred === 'gif' || preferred === 'normalize')
      message.textContent =
        preferred === 'gif'
          ? 'Choose a video for animation.'
          : 'Choose a file with audio for normalization.';
    const mute = el('input', { type: 'checkbox' });
    const silent = el('label', { className: 'row net-toggle' }, mute, 'Remove sound');
    const estimate = text('small', '');
    const length = text('strong', '');
    const fields = [];
    function boundary(label, value) {
      const time = el('input', {
        type: 'number',
        inputMode: 'decimal',
        min: 0,
        max: s.duration / 1000,
        step: 0.001,
        value: value / 1000,
      });
      const slider = el('input', { type: 'range', min: 0, max: s.duration, step: 1, value });
      slider.setAttribute('aria-label', label + ' position');
      function set(ms) {
        time.value = ms / 1000;
        slider.value = ms;
        update();
      }
      slider.oninput = () => {
        set(+slider.value);
        if (preview.readyState) preview.currentTime = +slider.value / 1000;
      };
      time.oninput = () => {
        slider.value = Math.round(time.valueAsNumber * 1000) || 0;
        update();
      };
      fields.push(time);
      return block(
        'stack cut',
        el('label', {}, label + ' (sec)', time),
        slider,
        btn('Use playhead', () => set(Math.min(s.duration, Math.round(preview.currentTime * 1000)))),
      );
    }
    const range = block(
      'cut-grid',
      boundary('Start', 0),
      boundary('End', mode.value === 'gif' ? Math.min(s.duration, 5000) : s.duration),
    );
    const shorten = btn('Use 5 seconds from start', () => {
      const end = Math.min(s.duration, Math.round(fields[0].valueAsNumber * 1000) + 5000);
      fields[1].value = end / 1000;
      fields[1].oninput();
    });
    function values() {
      return [mode.value, ...fields.map((x) => Math.round(x.valueAsNumber * 1000)), mute.checked];
    }
    const play = btn('Preview clip', async () => {
      const [, a, b] = values();
      playbackStart = a / 1000;
      playbackEnd = b / 1000;
      preview.currentTime = a / 1000;
      try {
        await preview.play();
      } catch {
        message.textContent = 'Preview unavailable for this file. You can still try exporting.';
      }
    });
    const start = btn(
      'Export copy',
      () => {
        preview.pause();
        const error = api.exportClip(...values());
        if (error) message.textContent = error;
        else poll(true);
      },
      'primary',
    );
    function update() {
      const [kind, a, b] = values();
      const loop = ['gif', 'webp'].includes(kind);
      shorten.hidden = !loop;
      silent.hidden = loop || kind === 'normalize' || kind === 'audio' || !s.audio;
      preview.muted = loop || (!silent.hidden && mute.checked);
      const valid = a >= 0 && b <= s.duration && b - a >= 100;
      play.disabled = start.disabled = !valid;
      const speed = kind === 'slow' ? 0.5 : kind === 'fast' ? 2 : 1;
      preview.playbackRate = speed;
      preview.style.transform =
        kind === 'right'
          ? 'rotate(90deg) scale(.55)'
          : kind === 'left'
            ? 'rotate(-90deg) scale(.55)'
            : '';
      playbackEnd = null;
      length.textContent = valid ? clock(Math.round((b - a) / speed)) : 'Invalid range';
      if (!valid) {
        estimate.textContent = 'Choose at least 0.1 seconds within this file.';
        return;
      }
      if ((loop && b - a > 15000) || (kind === 'normalize' && b - a > 3600000)) {
        start.disabled = true;
        estimate.textContent = loop ? 'Select up to 15 seconds.' : 'Select up to one hour of audio.';
        return;
      }
      const plan = JSON.parse(api.estimate(...values()));
      if (loop) {
        estimate.textContent =
          kind.toUpperCase() +
          ' · ' +
          plan.width +
          ' × ' +
          plan.height +
          ' · 12 fps · silent loop. Preview shows the source range.';
        return;
      }
      if (kind === 'normalize') {
        estimate.textContent =
          'WAV · −16 LUFS target · 48 kHz stereo · About ' +
          sizes(plan.bytes) +
          '. Preview plays original levels.';
        return;
      }
      const format =
        kind === 'audio' ? 'M4A · AAC' : 'MP4 · H.264 · ' + plan.width + ' × ' + plan.height;
      estimate.textContent =
        format +
        ' · About ' +
        sizes(plan.bytes) +
        (plan.bytes >= originalBytes
          ? ' · May be larger than the original.'
          : '. Actual size may vary.');
    }
    mute.onchange = mode.onchange = update;
    update();
    return block(
      'box stack',
      block('row', text('h2', 'Clip range'), length),
      range,
      el('label', {}, 'Output', mode),
      silent,
      shorten,
      estimate,
      el('label', { className: 'row net-toggle' }, repeat, 'Repeat preview'),
      block('row studio-actions', play, start),
      text('small', 'Your original stays unchanged. Keep Hub open while exporting.'),
      btn('Close file', () => {
        api.reset();
        poll(true);
      }),
    );
  }
  const progress = el('progress', { max: 100 });
  function poll(force = false) {
    if (copying || !visible()) return;
    const raw = api.status();
    if (!force && raw === last) return;
    last = raw;
    const s = JSON.parse(raw);
    message.textContent = s.message || '';
    choose.disabled = !['idle', 'ready'].includes(s.state);
    if (s.state === 'idle') idle();
    if (s.state === 'reading') message.textContent = 'Reading media…';
    if (s.state === 'ready') {
      preview.hidden = false;
      if (!controls) controls = options(s);
      content.replaceChildren(controls);
    }
    if (s.state === 'encoding') {
      preview.hidden = true;
      progress.value = s.progress;
      message.textContent = s.message || 'Exporting on this phone · ' + s.progress + '%';
      if (!content.contains(progress))
        content.replaceChildren(
          block(
            'box stack',
            progress,
            text('p', 'Keep Hub open until your copy is ready.'),
            btn(
              'Cancel export',
              () => {
                api.cancel();
                poll(true);
              },
              'bad',
            ),
          ),
        );
    }
    if (['done', 'choosing', 'saving'].includes(s.state)) {
      preview.hidden = true;
      if (s.state !== 'done') {
        content.replaceChildren(
          text('p', s.state === 'saving' ? 'Saving copy…' : 'Choose a destination…'),
        );
        return;
      }
      content.replaceChildren(
        block(
          'box stack',
          text('h2', 'Export ready'),
          text('strong', s.name),
          text('small', sizes(s.bytes) + ' · Original ' + sizes(originalBytes)),
          btn(
            'Save As',
            () => {
              api.save();
              poll(true);
            },
            'primary',
          ),
          s.share
            ? btn('Share saved copy', () => api.share())
            : text('small', 'Save a copy to share it from Android.'),
          block(
            'row',
            btn('Edit again', () => {
              if (s.share || confirm('Discard the unsaved export?')) {
                api.again();
                poll(true);
              }
            }),
            btn('Finish', () => {
              if (s.share || confirm('Discard the unsaved export?')) {
                api.reset();
                poll(true);
              }
            }),
          ),
        ),
      );
    }
  }
  setInterval(() => poll(), 450);
  return {
    library,
    pause: () => preview.pause(),
    select(id) {
      preferred =
        { 'video-compress': 'balanced', trim: 'trim', animation: 'gif', normalize: 'normalize' }[id] ||
        null;
      if (!controls && !blobUrl) idle();
      const menu = controls?.querySelector('select');
      if (menu && preferred && Array.from(menu.options).some((o) => o.value === preferred)) {
        menu.value = preferred;
        menu.onchange();
      }
    },
    render() {
      $('stats').textContent = 'On this phone · No internet required';
      $('content').append(panel);
      poll(true);
    },
  };
}
