/*!
UnRAR source code may be used in any software to handle
      RAR archives without limitations free of charge, but cannot be
      used to develop RAR (WinRAR) compatible archiver and to
      re-create RAR compression algorithm, which is proprietary.
      Distribution of modified UnRAR source code in separate form
      or as a part of other software is permitted, provided that
      full text of this paragraph, starting from "UnRAR source code"
      words, is included in license, or in documentation if license
      is not available, and in source code comments of resulting package.
*/
// Convert supported local documents to a bounded, image-only reading copy.
// Never render untrusted HTML in the WebView or extract archive paths to disk.
import {
  ZipReader,
  BlobReader,
  Uint8ArrayWriter,
  ZipWriter,
  BlobWriter,
} from '@zip.js/zip.js/lib/zip-core-native.js';
import { createExtractorFromData } from '../.build/reader-rar/index.esm.js';
import { parseDocument, DomUtils } from 'htmlparser2';
const MB = 1048576;
const check = (ok) => {
  if (!ok) throw Error('Unreadable or oversized book. Choose an unencrypted, single-volume file.');
};
let total = 0,
  count = 0;
const writer = new ZipWriter(new BlobWriter(), { level: 0, useWebWorkers: false });
async function page(blob, ext = 'jpg') {
  check(++count <= 500 && blob.size <= 24 * MB && (total += blob.size) <= 256 * MB);
  await writer.add(String(count) + '.' + ext, new BlobReader(blob));
  if (count % 5 === 0) postMessage({ progress: count });
}
const image = (filename) => filename.match(/\.(jpe?g|png|webp|gif)$/i)?.[1];
async function rar(file) {
  const extractor = await createExtractorFromData({
    data: await file.arrayBuffer(),
    wasmBinary: await (await fetch('/unrar.wasm')).arrayBuffer(),
  });
  const list = extractor.getFileList();
  check(!list.arcHeader.flags.volume && !list.arcHeader.flags.headerEncrypted);
  let bytes = 0;
  const names = [];
  for (const e of list.fileHeaders) {
    check(
      names.length < 600 &&
        !e.flags.encrypted &&
        !/(^\/|\\|:|(?:^|\/)\.\.(?:\/|$))/.test(e.name) &&
        e.unpSize <= 24 * MB &&
        (bytes += e.unpSize) <= 128 * MB,
    );
    names.push(e.name);
  }
  const pages = [];
  for (const { fileHeader: h, extraction } of extractor.extract().files) {
    if (image(h.name) && extraction) pages.push({ name: h.name, blob: new Blob([extraction]) });
  }
  pages.sort((a, b) => a.name.localeCompare(b.name, 'en', { numeric: true }));
  for (const p of pages) await page(p.blob, image(p.name));
}
async function pdf(file) {
  importScripts('/text-reader.js');
  const doc = await self.openTextPDF(new Uint8Array(await file.arrayBuffer()));
  check(doc.numPages <= 500);
  for (let i = 1; i <= doc.numPages; i++) {
    const p = await doc.getPage(i),
      v = p.getViewport({ scale: 1 });
    const viewport = p.getViewport({ scale: Math.min(2.2, 2000 / Math.max(v.width, v.height)) });
    const canvas = new OffscreenCanvas(Math.ceil(viewport.width), Math.ceil(viewport.height));
    await p.render({ canvasContext: canvas.getContext('2d'), viewport }).promise;
    await page(await canvas.convertToBlob({ type: 'image/jpeg', quality: 0.89 }));
    p.cleanup();
  }
  await doc.cleanup();
}
async function epub(file) {
  const zip = new ZipReader(new BlobReader(file), {
    useWebWorkers: false,
    checkCrc32: true,
    filenameValidation: 'strict',
  });
  const map = new Map();
  let bytes = 0;
  for await (const e of zip.getEntriesGenerator()) {
    check(!e.encrypted && map.size < 3000 && e.uncompressedSize <= 24 * MB && !map.has(e.filename));
    map.set(e.filename, e);
  }
  function join(base, href) {
    const u = new URL(href, new URL('/' + base, 'https://books.invalid'));
    check(u.origin === 'https://books.invalid');
    return decodeURIComponent(u.pathname.slice(1));
  }
  async function read(name) {
    const e = map.get(name);
    check(e && (bytes += e.uncompressedSize) <= 128 * MB);
    return e.getData(new Uint8ArrayWriter());
  }
  const tree = async (name) => {
    const data = await read(name);
    check(data.length <= 4 * MB);
    return parseDocument(new TextDecoder().decode(data));
  };
  const nodes = (root, tag) => DomUtils.getElementsByTagName(tag, root, true);
  const path = nodes(await tree('META-INF/container.xml'), 'rootfile')[0].attribs['full-path'];
  const opf = await tree(path);
  const refs = new Map(nodes(opf, 'item').map((n) => [n.attribs.id, n.attribs.href]));
  const canvas = new OffscreenCanvas(1000, 1440),
    ctx = canvas.getContext('2d');
  let y = 0;
  function clear() {
    ctx.fillStyle = '#faf6ec';
    ctx.fillRect(0, 0, 1000, 1440);
    ctx.fillStyle = '#1a2230';
    ctx.font = '34px serif';
    y = 0;
  }
  clear();
  async function flush() {
    if (y) await page(await canvas.convertToBlob({ type: 'image/jpeg', quality: 0.91 }));
    clear();
  }
  async function line(s) {
    if (y > 1280) await flush();
    ctx.fillText(s.trim(), 60, 80 + y, 880);
    y += 50;
  }
  for (const ref of nodes(opf, 'itemref')) {
    const name = join(path, refs.get(ref.attribs.idref));
    const doc = await tree(name);
    let buffer = '';
    async function paragraph() {
      const value = buffer.trim().replace(/\s+/g, ' ');
      buffer = '';
      if (!value) return;
      let row = '';
      for (const word of value.match(/\S{1,24}\s*/gu) || []) {
        if (row && ctx.measureText(row + word).width > 880) {
          await line(row);
          row = '';
        }
        row += word;
      }
      if (row) await line(row);
      y += 12;
    }
    async function walk(n, depth) {
      check(depth < 100);
      if (n.type === 'text') {
        buffer += n.data;
        return;
      }
      if (['head', 'script', 'style', 'iframe', 'object', 'noscript', 'nav'].includes(n.name)) return;
      if (['img', 'image'].includes(n.name)) {
        await paragraph();
        await flush();
        const src = n.attribs.src || n.attribs['xlink:href'] || n.attribs.href;
        if (src && !/^(?:[a-z]+:|\/\/)/i.test(src)) {
          const target = join(name, src);
          if (image(target) && map.has(target))
            await page(new Blob([await read(target)]), image(target));
        }
        return;
      }
      for (const child of n.children || []) await walk(child, depth + 1);
      if (/^(p|br|div|li|h[1-6]|section|tr)$/.test(n.name)) await paragraph();
    }
    await walk(doc, 0);
    await paragraph();
    await flush();
  }
  await zip.close();
}
self.onmessage = async ({ data: { file, ext } }) => {
  try {
    check(file.size <= 128 * MB);
    await { pdf, epub, cbr: rar }[ext](file);
    check(count > 0);
    postMessage({ book: await writer.close() });
  } catch (e) {
    postMessage({ error: e.message || 'Cannot import this book.' });
  }
};
