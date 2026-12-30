// A single selected document and page own each draft. No form or signature data is persisted.
export function markup({ el, btn, block, text }) {
  const panel = block('stack'),
    content = block('stack'),
    status = text('small', '');
  let current = null;
  function reset() {
    current?.worker?.terminate();
    current = null;
    status.textContent = '';
    content.replaceChildren();
    panel.replaceChildren();
  }
  function fields(job, list) {
    if (!list.length) {
      status.textContent = 'No supported editable form fields found.';
      return;
    }
    const inputs = list.map((field) => {
      const node =
        field.kind === 'check'
          ? el('input', { type: 'checkbox', checked: field.value })
          : field.kind === 'choice'
            ? el(
                'select',
                {},
                ['', ...field.options].map((value) =>
                  el('option', { value, selected: value === field.value }, value),
                ),
              )
            : el('input', { type: 'text', value: field.value, autocomplete: 'off' });
      content.append(
        el('label', { className: field.kind === 'check' ? 'row net-toggle' : '' }, field.name, node),
      );
      return () => ({
        name: field.name,
        kind: field.kind,
        value: field.kind === 'check' ? node.checked : node.value,
      });
    });
    const flat = el('input', { type: 'checkbox' });
    content.append(el('label', { className: 'row net-toggle' }, flat, 'Flatten all fields in the copy'));
    job.data = () => ({ fields: inputs.map((fn) => fn()), flatten: flat.checked });
    status.textContent =
      'Check the fields before exporting. Complex fields and some character sets are unsupported.';
  }
  function redaction(job, index, paper, ink, digest) {
    const ctx = ink.getContext('2d');
    const previous = job.marks[index];
    if (previous && previous.digest !== digest) {
      delete job.marks[index];
      status.textContent = 'The page changed. Draw its rectangles again.';
    } else
      status.textContent =
        'Drag over private details on page ' +
        (index + 1) +
        '. Leave a little extra space around the edges.';
    const boxes = job.marks[index]?.boxes || [];
    const summary = text('small', '');
    const undo = btn('Undo last box', () => {
      boxes.pop();
      paint();
    });
    const clear = btn('Clear this page', () => {
      boxes.length = 0;
      paint();
    });
    function paint(ghost) {
      if (boxes.length) job.marks[index] = { digest, boxes };
      else delete job.marks[index];
      ctx.clearRect(0, 0, ink.width, ink.height);
      ctx.fillStyle = '#000';
      for (const box of boxes) ctx.fillRect(...box);
      if (ghost) ctx.fillRect(...ghost);
      const pages = Object.keys(job.marks).map((i) => +i + 1);
      summary.textContent = pages.length ? 'Marked pages · ' + pages.join(', ') : 'No areas marked yet.';
      undo.disabled = clear.disabled = !boxes.length;
    }
    let start = null;
    function point(e) {
      const r = ink.getBoundingClientRect();
      return [
        Math.max(0, Math.min(ink.width, ((e.clientX - r.left) * ink.width) / r.width)),
        Math.max(0, Math.min(ink.height, ((e.clientY - r.top) * ink.height) / r.height)),
      ];
    }
    function rect(e) {
      const [a, b] = point(e);
      const x = Math.floor(Math.min(start.x, a)),
        y = Math.floor(Math.min(start.y, b));
      return [x, y, Math.ceil(Math.max(start.x, a)) - x, Math.ceil(Math.max(start.y, b)) - y];
    }
    ink.onpointerdown = (e) => {
      if (start) return;
      const [x, y] = point(e);
      ink.setPointerCapture(e.pointerId);
      start = { x, y, id: e.pointerId };
    };
    ink.onpointermove = (e) => {
      if (start?.id === e.pointerId) paint(rect(e));
    };
    ink.onpointerup = (e) => {
      if (start?.id !== e.pointerId) return;
      const box = rect(e);
      if (box[2] && box[3]) boxes.push(box);
      start = null;
      paint();
    };
    ink.onlostpointercapture = (e) => {
      if (start?.id === e.pointerId) {
        start = null;
        paint();
      }
    };
    job.data = () => (!start && Object.keys(job.marks).length ? { marks: job.marks } : null);
    content.append(block('markup-paper', paper, ink), block('row', undo, clear), summary);
    paint();
  }
  async function draw(job, index) {
    status.textContent = 'Rendering page…';
    content.replaceChildren();
    job.data = null;
    const request = ++job.request;
    try {
      const masking = job.kind === 'redact';
      const response = await fetch('/raster/' + job.id + '/' + index + (masking ? '/redact' : '/full'), {
        cache: 'no-store',
      });
      if (!response.ok) throw Error();
      const blob = await response.blob();
      const digest = masking
        ? String(new Uint8Array(await crypto.subtle.digest('SHA-256', await blob.arrayBuffer())))
        : null;
      const page = await createImageBitmap(blob);
      if (current !== job || request !== job.request) {
        page.close();
        return;
      }
      const props = { width: page.width, height: page.height };
      const paper = el('canvas', props),
        ink = el('canvas', props);
      paper.getContext('2d').drawImage(page, 0, 0);
      page.close();
      if (masking) return redaction(job, index, paper, ink, digest);
      const ctx = ink.getContext('2d');
      const color = el(
        'select',
        {},
        el('option', { value: '#151923' }, 'Black pen'),
        el('option', { value: '#1945bf' }, 'Blue pen'),
        el('option', { value: '#ffd80066' }, 'Highlighter'),
      );
      let active = null,
        marked = false;
      function point(e) {
        const r = ink.getBoundingClientRect();
        return [
          ((e.clientX - r.left) * ink.width) / r.width,
          ((e.clientY - r.top) * ink.height) / r.height,
        ];
      }
      ink.onpointerdown = (e) => {
        if (active !== null) return;
        active = e.pointerId;
        ink.setPointerCapture(active);
        ctx.beginPath();
        ctx.lineWidth = ink.width * (color.selectedIndex === 2 ? 0.028 : 0.004);
        ctx.strokeStyle = color.value;
        ctx.lineCap = 'round';
        ctx.moveTo(...point(e));
      };
      ink.onpointermove = (e) => {
        if (active !== e.pointerId) return;
        const p = point(e);
        ctx.lineTo(...p);
        ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(...p);
        marked = true;
      };
      ink.onlostpointercapture = (e) => {
        if (active === e.pointerId) active = null;
      };
      job.data = () => (marked ? { index, ink: ink.toDataURL('image/png') } : null);
      content.append(
        block(
          'row',
          color,
          btn('Clear drawing', () => {
            ctx.clearRect(0, 0, ink.width, ink.height);
            marked = false;
          }),
        ),
        block('markup-paper', paper, ink),
      );
      status.textContent =
        'Draw on page ' +
        (index + 1) +
        '. This adds a visual mark only. Loading another page clears the drawing.';
    } catch {
      if (current === job)
        status.textContent = 'Cannot preview that page. Check the page number and file.';
    }
  }
  function show(selection, kind) {
    panel.hidden = !['forms', 'ink', 'redact'].includes(kind);
    if (panel.hidden) return;
    if (selection.length !== 1) {
      reset();
      panel.append(text('small', 'Select one PDF.'));
      return;
    }
    const id = selection[0].id;
    if (current?.id === id && kind === current.kind) return;
    reset();
    const job = (current = { kind, id, request: 0, marks: {} });
    if (kind === 'forms') {
      panel.append(
        btn('Load form fields', (button) => {
          status.textContent = 'Reading form…';
          button.disabled = true;
          const worker = (job.worker = new Worker('/documents-worker.js'));
          worker.onmessage = ({ data }) => {
            if (job !== current) return;
            if (data.error) status.textContent = data.error;
            if (data.fields) fields(job, data.fields);
            worker.terminate();
          };
          worker.onerror = () => {
            status.textContent = 'Unable to read the form.';
            worker.terminate();
          };
          worker.postMessage({ inspect: selection[0] });
        }),
      );
    } else {
      const max = kind === 'redact' ? 50 : 500;
      const n = el('input', { type: 'number', value: 1, min: 1, max });
      panel.append(
        el('label', {}, 'Page to mark', n),
        btn('Load page', () => {
          if (!n.value || !n.validity.valid) {
            status.textContent = 'Choose a page from 1 to ' + max + '.';
            return;
          }
          return draw(job, +n.value - 1);
        }),
      );
    }
    panel.append(status, content);
  }
  return { panel, show, reset, data: () => current?.data?.() };
}
