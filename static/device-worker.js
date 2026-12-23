importScripts('/pdf.js', '/qr.js');
onmessage = async ({ data: { mode, files, width, height, format, value } }) => {
  try {
    if (mode === 'qr') {
      qrcode.stringToBytes = qrcode.stringToBytesFuncs['UTF-8'];
      const q = qrcode(0, 'M');
      q.addData(value);
      q.make();
      const n = q.getModuleCount(),
        canvas = new OffscreenCanvas((n + 8) * 8, (n + 8) * 8),
        c = canvas.getContext('2d');
      c.fillStyle = 'white';
      c.fillRect(0, 0, canvas.width, canvas.height);
      c.fillStyle = 'black';
      for (let i = 0; i < n; i++)
        for (let j = 0; j < n; j++) if (q.isDark(i, j)) c.fillRect((j + 4) * 8, (i + 4) * 8, 8, 8);
      postMessage({ blob: await canvas.convertToBlob(), name: 'code.png' });
    } else {
      const pdf = mode === 'scan' ? await PDFLib.PDFDocument.create() : null;
      for (const [i, { file, angle, crop }] of files.entries()) {
        const image = await createImageBitmap(file);
        const [l, t, r, b] = crop.map(Number);
        if (crop.some((v) => v < 0 || v > 95) || l + r >= 100 || t + b >= 100)
          throw Error('Choose smaller margins.');
        const w = (image.width * (100 - l - r)) / 100,
          h = (image.height * (100 - t - b)) / 100;
        const scale =
          mode === 'resize'
            ? Math.min(width / w, height / h, 1)
            : pdf
              ? Math.min(1, 2400 / Math.max(w, h))
              : 1;
        const W = Math.max(1, Math.round(w * scale)),
          H = Math.max(1, Math.round(h * scale));
        if (W * H > 48000000) throw Error('Photo too large. Resize it first.');
        const canvas = new OffscreenCanvas(angle % 180 ? H : W, angle % 180 ? W : H),
          c = canvas.getContext('2d');
        const type = pdf
          ? 'image/jpeg'
          : mode === 'clean'
            ? ['image/jpeg', 'image/webp'].includes(file.type)
              ? file.type
              : 'image/png'
            : format;
        if (type === 'image/jpeg') {
          c.fillStyle = 'white';
          c.fillRect(0, 0, canvas.width, canvas.height);
        }
        c.translate(canvas.width / 2, canvas.height / 2);
        c.rotate((angle * Math.PI) / 180);
        c.drawImage(
          image,
          (image.width * l) / 100,
          (image.height * t) / 100,
          w,
          h,
          -W / 2,
          -H / 2,
          W,
          H,
        );
        image.close();
        const blob = await canvas.convertToBlob({ type, quality: 0.94 });
        if (pdf) {
          const pic = await pdf.embedJpg(await blob.arrayBuffer());
          const page = pdf.addPage([canvas.width * 0.5, canvas.height * 0.5]);
          page.drawImage(pic, { width: page.getWidth(), height: page.getHeight() });
        } else postMessage({ blob, name: 'photo-' + (i + 1) + '.' + blob.type.split('/')[1] });
      }
      if (pdf)
        postMessage({
          blob: new Blob([await pdf.save()], { type: 'application/pdf' }),
          name: 'scan.pdf',
        });
    }
    postMessage({ done: true });
  } catch (e) {
    postMessage({ error: String(e) });
  }
};
