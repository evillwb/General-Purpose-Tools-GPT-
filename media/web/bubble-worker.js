import { readFile } from '../android/local-files.js';
importScripts('/ocr-core.js');
self.onmessage = async ({ data: { blob, lang } }) => {
  try {
    if (!['eng', 'jpn', 'chi_sim'].includes(lang)) throw Error();
    const core = await TesseractCore({ wasmBinary: await readFile('/ocr-core.wasm', 6 * 1048576) });
    core.FS.writeFile(
      '/' + lang + '.traineddata',
      await readFile('/' + lang + '.traineddata', 12 * 1048576),
    );
    core.FS.writeFile('/input', new Uint8Array(await blob.arrayBuffer()));
    const api = new core.TessBaseAPI();
    if (api.Init('/', lang, 1) !== 0 || api.SetImageFile(1, 0) !== 0) throw Error();
    api.SetPageSegMode(lang === 'jpn' ? 5 : 6);
    if (api.Recognize(null) < 0) throw Error();
    postMessage({ text: api.GetUTF8Text().trim() });
  } catch {
    postMessage({ error: 'Recognition failed. Try a clearer speech bubble.' });
  }
};
