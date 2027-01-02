import { indexFile } from './library-files.js';
function timestamp(ms) {
  return new Date(ms).toISOString().slice(11, 23).replace('.', ',');
}
export function generator({ el, text, btn, block, dialog, node, status, sourceFile, apply }) {
  let translated = false,
    job,
    source = '';
  const language = el(
    'select',
    { ariaLabel: 'Spoken language' },
    ...['auto', 'en', 'zh', 'ja', 'ms', 'ko', 'es', 'de', 'fr', 'id'].map((code) =>
      el(
        'option',
        { value: code },
        code === 'auto' ? 'Auto detect' : new Intl.DisplayNames(['en'], { type: 'language' }).of(code),
      ),
    ),
  );
  const translate = el('input', { type: 'checkbox' });
  const save = btn('Save SRT', () => indexFile(translated ? 'english.srt' : 'captions.srt', source));
  const cancel = btn('Cancel generation', () => {
    stop();
    status.textContent = 'Stopped.';
  });
  function stop() {
    job?.terminate();
    job = null;
    start.disabled = language.disabled = translate.disabled = false;
    cancel.hidden = true;
  }
  dialog.addEventListener('close', stop, { once: true });
  save.hidden = cancel.hidden = true;
  const start = btn('Generate subtitles', async () => {
    try {
      if (!node.currentSrc.startsWith('blob:') || !(node.duration <= 1800))
        throw Error('Choose a local video up to 30 minutes.');
      node.pause();
      const url = node.currentSrc;
      status.textContent = 'Decoding audio on this device…';
      save.hidden = start.disabled = language.disabled = translate.disabled = true;
      cancel.hidden = false;
      const worker = (job = new Worker('/speech-worker.js', { type: 'module' }));
      worker.onerror = () => {
        stop();
        status.textContent = 'Local speech worker unavailable.';
      };
      worker.onmessage = ({ data }) => {
        if (job !== worker) return;
        if ('progress' in data) {
          status.textContent = 'Transcribing locally · ' + data.progress + '%';
          return;
        }
        stop();
        if (data.error || !data.cues.length) {
          status.textContent = data.error || 'No clear speech detected.';
          return;
        }
        if (node.currentSrc !== url) {
          status.textContent = 'Video changed. Try again.';
          return;
        }
        source = data.cues
          .map(([a, b, t], i) => i + 1 + '\n' + timestamp(a) + ' --> ' + timestamp(b) + '\n' + t + '\n')
          .join('\n');
        translated = translate.checked;
        apply(source);
        save.hidden = false;
        status.textContent =
          data.cues.length + ' cues generated. Review timing and transcription before sharing.';
      };
      const res = await sourceFile();
      if (!res || res.size > 512 * 1048576) throw Error('Choose a video under 512 MB.');
      const audio = await new OfflineAudioContext(1, 1, 16000).decodeAudioData(await res.arrayBuffer());
      if (job !== worker) return;
      const mono = new Float32Array(audio.length);
      for (let c = 0; c < audio.numberOfChannels; c++) {
        const channel = audio.getChannelData(c);
        for (let i = 0; i < mono.length; i++) mono[i] += channel[i] / audio.numberOfChannels;
      }
      status.textContent = 'Loading Whisper Tiny…';
      worker.postMessage({ audio: mono, language: language.value, translate: translate.checked }, [
        mono.buffer,
      ]);
    } catch (e) {
      stop();
      status.textContent =
        e.name === 'EncodingError' ? 'Unsupported audio. Try MP4 with AAC.' : e.message;
    }
  });
  return block(
    'stack box',
    text('strong', 'Local subtitles'),
    text('small', 'Whisper Tiny · up to 30 minutes and 512 MB. Keep this panel open.'),
    block('row', language, el('label', { className: 'row' }, translate, 'Translate to English')),
    block('row', start, cancel, save),
  );
}
