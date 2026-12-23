function practice(job) {
  const { tracks, header, bars, bpm } = job.data.studio;
  const mixer = h('div', { class: 'mix' }),
    timeline = h('input', {
      type: 'range',
      min: 0,
      max: 0,
      step: 0.01,
      value: 0,
      'aria-label': 'Position',
    }),
    display = h('output', {}),
    notice = h('small', { role: 'status' }),
    loop = h('input', { type: 'checkbox' }),
    speed = h(
      'select',
      { 'aria-label': 'Practice speed' },
      [1, 0.75, 0.5].map((v) => h('option', { value: v }, v + '×')),
    ),
    play = h('button', { class: 'main' }, 'Play'),
    ab = h('small', {}),
    sheet = h('div', { class: 'tab-scroll' });
  let a = 0,
    b = 0,
    playing = false,
    stopped = false,
    frame,
    activeBar = -1;
  function toggle(label, callback) {
    const el = h(
      'button',
      {
        class: 'small',
        'aria-pressed': 'false',
        onclick: () => {
          const on = el.getAttribute('aria-pressed') !== 'true';
          el.setAttribute('aria-pressed', String(on));
          el.classList.toggle('on', on);
          callback(on);
        },
      },
      label,
    );
    return el;
  }
  const channels = tracks.map((name) => {
    const audio = new Audio(job.files.find((f) => f.name === name + '.mp3').url);
    audio.preload = 'auto';
    audio.preservesPitch = true;
    const channel = { audio, name, solo: false, mute: false };
    channel.muteButton = toggle('Mute', (v) => {
      channel.mute = v;
      update();
    });
    channel.soloButton = toggle('Solo', (v) => {
      channel.solo = v;
      update();
    });
    mixer.append(
      h(
        'div',
        { class: 'row' },
        h('strong', { class: 'grow' }, name),
        channel.muteButton,
        channel.soloButton,
      ),
    );
    audio.onerror = () => {
      pause();
      notice.textContent = 'Audio unavailable. The session may have expired.';
    };
    return channel;
  });
  const master = channels[0].audio;
  const clock = (s) => Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0');
  const duration = () => (Number.isFinite(master.duration) ? master.duration : 0);
  function update() {
    const solo = channels.some((c) => c.solo);
    channels.forEach((c) => {
      c.audio.muted = c.mute || (solo && !c.solo);
    });
  }
  function seek(t) {
    channels.forEach((c) => {
      c.audio.currentTime = t;
    });
    paint();
  }
  function paint() {
    const time = master.currentTime;
    timeline.max = duration();
    timeline.value = time;
    display.textContent = clock(time) + ' / ' + clock(duration());
    ab.textContent = 'A ' + a.toFixed(1) + 's · B ' + (b || duration()).toFixed(1) + 's';
    const bar = Math.floor((time * bpm) / 240);
    if (bar !== activeBar) {
      sheet.children[activeBar]?.classList.remove('current');
      activeBar = bar;
      const el = sheet.children[bar];
      if (el) {
        el.classList.add('current');
        sheet.scrollTop = el.offsetTop;
      }
    }
  }
  function tick() {
    if (!playing || stopped) return;
    const time = master.currentTime;
    if (loop.checked && b > a && time >= b) seek(a);
    else
      channels.slice(1).forEach(({ audio }) => {
        if (audio.readyState >= 2 && Math.abs(audio.currentTime - time) > 0.045)
          audio.currentTime = time;
      });
    paint();
    frame = requestAnimationFrame(tick);
  }
  function pause() {
    playing = false;
    cancelAnimationFrame(frame);
    channels.forEach((c) => c.audio.pause());
    play.textContent = 'Play';
  }
  async function start() {
    if (master.ended || (loop.checked && (master.currentTime < a || (b && master.currentTime >= b))))
      seek(loop.checked ? a : 0);
    playing = true;
    play.textContent = 'Pause';
    try {
      await Promise.all(channels.map((c) => c.audio.play()));
      tick();
    } catch {
      if (playing) {
        pause();
        notice.textContent = 'Playback interrupted. Tap Play to retry.';
      }
    }
  }
  play.onclick = () => (playing ? pause() : start());
  master.onloadedmetadata = paint;
  master.onended = () => {
    pause();
    if (loop.checked) {
      seek(a);
      start();
    }
  };
  speed.onchange = () =>
    channels.forEach((c) => {
      c.audio.playbackRate = Number(speed.value);
    });
  timeline.oninput = () => seek(+timeline.value);
  bars.forEach((tab, i) =>
    sheet.append(
      h(
        'button',
        { class: 'measure', onclick: () => seek((i * 240) / bpm) },
        'Bar ' + (i + 1),
        h('pre', {}, tab),
      ),
    ),
  );
  openDialog(
    'Practice studio',
    h('p', { class: 'muted' }, header),
    mixer,
    tracks.includes('guitar')
      ? h(
          'button',
          {
            onclick: () => {
              channels.forEach((c) => {
                if (c.solo) c.soloButton.click();
                if (c.mute !== (c.name === 'guitar')) c.muteButton.click();
              });
            },
          },
          'Backing track',
        )
      : null,
    timeline,
    h('div', { class: 'row' }, play, display, h('div', { class: 'grow' }), h('label', {}, speed)),
    h(
      'div',
      { class: 'row' },
      h(
        'button',
        {
          onclick: () => {
            a = master.currentTime;
            if (b <= a) b = 0;
            paint();
          },
        },
        'Set A',
      ),
      h(
        'button',
        {
          onclick: () => {
            if (master.currentTime > a + 0.15) {
              b = master.currentTime;
              loop.checked = true;
              seek(a);
            } else notice.textContent = 'Set B after A.';
          },
        },
        'Set B',
      ),
      h('label', { class: 'check' }, loop, 'Loop'),
      ab,
    ),
    notice,
    sheet,
  );
  paint();
  $('#dialog').addEventListener(
    'close',
    () => {
      stopped = true;
      pause();
      channels.forEach(({ audio }) => {
        audio.onerror = null;
        audio.removeAttribute('src');
        audio.load();
      });
    },
    { once: true },
  );
}
