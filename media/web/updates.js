export function updates({ el, text, block, btn, settings }) {
  const api = window.HubUpdates;
  if (!api) return null;
  const title = text('summary', 'App updates');
  const message = el('small', { role: 'status' });
  const daily = el('input', { type: 'checkbox', onchange: () => act(() => api.daily(daily.checked)) });
  const check = btn('Check now', () => act(() => api.check()));
  const download = btn('Download APK', () => act(() => api.download()), 'primary');
  const cancel = btn('Cancel', () => api.cancel());
  const panel = el(
    'details',
    { className: 'box docs hub-update' },
    title,
    block(
      'stack',
      message,
      block('row', check, download, cancel),
      el('label', { className: 'row net-toggle' }, daily, 'Check GitHub daily when Hub opens'),
      text(
        'small',
        'Downloads use your Wi-Fi setting. Hub verifies the signature before you save. Open the saved APK in Files to install it.',
      ),
    ),
  );
  let timer;
  function act(action) {
    action();
    refresh();
  }
  function refresh() {
    clearTimeout(timer);
    const info = JSON.parse(api.status());
    const busy = info.state !== 'idle';
    settings.classList.toggle('has-update', !!info.available);
    settings.title = info.available ? 'Update available · ' + info.available : 'Settings';
    title.textContent = info.available
      ? 'Update available · ' + info.available
      : 'App updates · ' + info.current;
    message.textContent = info.message || 'Check GitHub for a newer Android version.';
    check.disabled = busy;
    download.hidden = !info.available;
    download.disabled = busy;
    daily.checked = info.daily;
    cancel.hidden = !['checking', 'downloading'].includes(info.state);
    if (busy) timer = setTimeout(refresh, 500);
  }
  refresh();
  return panel;
}
