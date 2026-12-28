// The paired renderer has no native JavaScript interface. Navigation back is intercepted locally.
window.androidTools = true;
showMedia = (id) => {
  location.href = '/back-to-library?action=' + (id || 'library');
};
$('#open-media').textContent = '← Media library';
$('#open-settings').hidden = true;
document.addEventListener('click', (event) => {
  const link = event.target.closest('a[download]');
  if (!link) return;
  const item = link.href.startsWith('blob:') ? link.href : link.pathname;
  if (!item.startsWith('blob:') && !item.startsWith('/api/')) return;
  event.preventDefault();
  location.href = '/save-local?' + new URLSearchParams({ item, name: link.download });
});
