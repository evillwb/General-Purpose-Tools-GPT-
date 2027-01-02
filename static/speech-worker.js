import { configureWasm, initWhisper } from './speech-runtime.js';
configureWasm({
  worker: false,
  threads: false,
  jsPath: new URL('/whisper-node.js', location.href).href,
  wasmPath: new URL('/whisper-node.wasm', location.href).href,
});
self.onmessage = async ({ data: { audio, translate, language } }) => {
  try {
    const model = await initWhisper({
      filePath: new URL('/tiny.bin', location.href).href,
      useGpu: false,
      cacheModel: false,
    });
    const cues = [];
    for (let offset = 0; offset < audio.length; offset += 16000 * 120) {
      const part = audio.subarray(offset, offset + 16000 * 120);
      postMessage({ progress: Math.floor((offset / audio.length) * 100) });
      const result = await model.transcribeData(part, { language, translate, maxThreads: 1 }).promise;
      for (const { t0, t1, text, noSpeechProb } of result.segments) {
        const start = offset / 16 + t0,
          end = Math.min(audio.length / 16, offset / 16 + t1);
        if (end > start && text.trim() && !(noSpeechProb > 0.85))
          cues.push([Math.round(start), Math.round(end), text.trim()]);
      }
    }
    await model.release();
    postMessage({ cues });
  } catch (error) {
    postMessage({ error: 'Unable to run local Whisper. Check free memory and WebView support.' });
  }
};
