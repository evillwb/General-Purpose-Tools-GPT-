extras.push({
  id: 'shuttle',
  name: 'Clipboard & file shelf',
  category: 'Shuttle',
  missing: [],
  description: 'Move text and files between your devices.',
  open: openShelf,
});
function openShelf() {
  const base = '/api/shuttle',
    message = h('small', { role: 'status' }),
    text = h('textarea', { rows: 4, placeholder: 'Paste or type a message' }),
    shared = h('pre'),
    list = h('div', { class: 'field' }),
    ttl = h('small', { class: 'muted' });
  const picker = filePicker({ multiple: true });
  let closed = false,
    timer;
  const action = (fn) => async () => {
    try {
      message.textContent = '';
      await fn();
      await refresh();
    } catch (e) {
      message.textContent = e.message;
    }
  };
  async function refresh() {
    const data = await api(base);
    shared.dataset.value = data.text;
    shared.textContent = data.text || 'Clipboard empty';
    ttl.textContent = 'Shared for ' + data.minutes + ' minutes · ' + data.files.length + ' files';
    list.replaceChildren(
      ...data.files.map((f) => {
        const href = base + '/files/' + f.id;
        return h(
          'div',
          { class: 'row' },
          h(
            'a',
            { class: 'grow', href, download: f.name, style: 'overflow-wrap:anywhere' },
            f.name + ' · ' + bytes(f.size),
          ),
          h('button', { onclick: action(() => api(href, { method: 'DELETE' })) }, 'Delete'),
        );
      }),
    );
  }
  async function pollShelf() {
    try {
      await refresh();
    } catch (e) {
      message.textContent = e.message;
    }
    if (!closed) timer = setTimeout(pollShelf, 2500);
  }
  const send = (value) =>
    api(base + '/clipboard', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: value }),
    });
  openDialog(
    'Clipboard & file shelf',
    ttl,
    shared,
    h(
      'div',
      { class: 'row' },
      h(
        'button',
        {
          onclick: action(async () => {
            if (shared.dataset.value) await navigator.clipboard.writeText(shared.dataset.value);
          }),
        },
        'Copy shared text',
      ),
      h('button', { onclick: action(() => send('')) }, 'Clear'),
    ),
    text,
    h(
      'div',
      { class: 'row' },
      h(
        'button',
        {
          onclick: action(async () => {
            text.value = await navigator.clipboard.readText();
          }),
        },
        'Paste',
      ),
      h(
        'button',
        {
          class: 'main',
          onclick: action(async () => {
            await send(text.value);
            text.value = '';
          }),
        },
        'Send text',
      ),
    ),
    message,
    h('h3', {}, 'Files'),
    list,
    picker.el,
    h(
      'button',
      {
        class: 'main',
        onclick: action(async () => {
          while (picker.files.length) {
            const form = new FormData();
            form.append('file', picker.files[0]);
            await api(base + '/files', { method: 'POST', body: form });
            picker.files.shift();
            picker.redraw();
          }
        }),
      },
      'Add to shelf',
    ),
  );
  $('#dialog').addEventListener(
    'close',
    () => {
      closed = true;
      clearTimeout(timer);
    },
    { once: true },
  );
  pollShelf();
}
