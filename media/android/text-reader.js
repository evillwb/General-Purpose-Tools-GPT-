// This bundle is loaded inside the conversion worker, only for PDF input.
// Use PDF.js's in-process message handler to avoid external worker and font URLs.
import { getDocument } from 'pdfjs-dist/legacy/build/pdf.mjs';
import { WorkerMessageHandler } from 'pdfjs-dist/legacy/build/pdf.worker.mjs';
globalThis.pdfjsWorker = { WorkerMessageHandler };
globalThis.openTextPDF = async (data) => {
  const task = getDocument({
    data,
    useWorkerFetch: false,
    disableFontFace: true,
    isEvalSupported: false,
    useWasm: false,
    disableWorkerRendering: true,
    stopAtErrors: false,
    verbosity: 0,
  });
  try {
    return await task.promise;
  } catch {
    throw Error('Use a readable PDF without password protection.');
  }
};
