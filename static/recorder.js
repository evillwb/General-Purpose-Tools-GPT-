// Capture and encode in this window. No upload or server access.
extras.push({
  id: 'screen-record', name: 'Screen recorder', category: 'On device',
  local: true, missing: [],
  description: 'Record a window or screen to a silent WebM video.',
  open: openRecorder,
});

function openRecorder() {
  const dialog = $('#dialog');
  if (!navigator.mediaDevices?.getDisplayMedia || !window.MediaRecorder ||
      !MediaRecorder.isTypeSupported('video/webm')) {
    openDialog('Screen recorder', h('p', {}, 'Screen capture is unavailable here. Use the Windows app or desktop Chrome over HTTPS.'));
    return;
  }
  let stream, encoder, timer, objectURL, closed = false;
  const preview = h('video', { muted: true, playsInline: true, controls: true,
    style: 'width:100%;max-height:42vh;background:#0d1018;border-radius:12px', hidden: true });
  const status = h('p', { role: 'status', class: 'muted' }, 'Choose a screen or window. Recording stays on this device.');
  const result = h('div', { class: 'row' });
  const record = h('button', { class:'main', onclick: begin }, 'Choose screen');
  const stop = h('button', { disabled:true, onclick: finish }, 'Stop recording');
  function release() {
    clearInterval(timer);
    stream?.getTracks().forEach(t => t.stop());
    stream = null;
  }
  function finish() {
    if (encoder && encoder.state !== 'inactive') encoder.stop();
    release();
    stop.disabled = true;
  }
  function discard() {
    if (objectURL) URL.revokeObjectURL(objectURL);
    preview.removeAttribute('src');
    preview.hidden = true;
    result.replaceChildren();
    objectURL = null;
  }
  async function begin() {
    if (objectURL && !confirm('Discard this preview and record again? Save a copy first if needed.')) return;
    record.disabled = true;
    let size = 0, chunks = [], reason = '';
    try {
      stream = await navigator.mediaDevices.getDisplayMedia({
        video: { frameRate: { ideal: 24, max: 30 }, width: { max: 1920 }, height: { max:1080 } },
        audio: false,
      });
      if (closed) { release(); return; }
      encoder = new MediaRecorder(stream, { mimeType: 'video/webm', videoBitsPerSecond: 3500000 });
      const started = performance.now();
      stream.getVideoTracks()[0].addEventListener('ended', finish, { once:true });
      encoder.ondataavailable = e => {
        if (!closed && e.data.size) {
          size += e.data.size;
          chunks.push(e.data);
          if (size >= 200 * 1024**2) { reason = 'Size limit reached. '; finish(); }
        }
      };
      encoder.onerror = () => { reason = 'Capture was interrupted. '; finish(); };
      encoder.onstop = () => {
        release();
        if (closed) return;
        stop.disabled = true;
        record.disabled = false;
        if (!size) { status.textContent = 'No frames captured. Try a different window.'; return; }
        objectURL = URL.createObjectURL(new Blob(chunks, { type:'video/webm' }));
        chunks = [];
        preview.src = objectURL;
        preview.hidden = false;
        result.replaceChildren(h('a', { href:objectURL, download:'Screen-'+Date.now()+'.webm' }, 'Save recording · '+bytes(size)));
        status.textContent = reason+'Save your recording before closing.';
        record.textContent = 'Record again';
      };
      encoder.start(1000);
      discard();
      stop.disabled = false;
      status.textContent = 'Recording · 0 s';
      timer = setInterval(() => {
        const seconds = Math.floor((performance.now()-started)/1000);
        status.textContent = 'Recording · '+seconds+' s · '+bytes(size);
        if (seconds >= 900) { reason = 'Time limit reached. '; finish(); }
      }, 500);
    } catch (err) {
      release();
      record.disabled = false;
      status.textContent = err.name === 'NotAllowedError' ? 'Screen selection cancelled or denied.' : 'Capture failed. Try another window or desktop Chrome.';
    }
  }
  openDialog('Screen recorder', h('p', {class:'muted'}, 'Video only · up to 15 minutes or 200 MB. Closing discards unsaved video.'),
    h('div',{class:'row'},record,stop), status, result, preview);
  dialog.addEventListener('close', () => { closed = true; finish(); discard(); }, { once:true });
}
