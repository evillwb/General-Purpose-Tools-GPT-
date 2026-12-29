// The paired renderer has no native JavaScript interface. Navigation back is intercepted locally.
window.androidTools = true;
showMedia = (id) => {
  location.href = '/back-to-library?action=' + (id || 'library');
};
$('#open-media').textContent = '← Toolbox';
$('#open-settings').hidden = true;
document.addEventListener('click', (event) => {
  const link = event.target.closest('a[download]');
  if (!link) return;
  const item = link.href.startsWith('blob:') ? link.href : link.pathname;
  if (!item.startsWith('blob:') && !item.startsWith('/api/')) return;
  event.preventDefault();
  location.href = '/save-local?' + new URLSearchParams({ item, name: link.download });
});

// Wait for the live registry so host availability and required dependencies remain authoritative.
const requestedTool = new URLSearchParams(location.search).get('tool');
if (requestedTool) {
  const refresh = refreshGrid;
  refreshGrid = () => {
    refresh();
    if (!connected) return;
    refreshGrid = refresh;
    const tile = [...document.querySelectorAll('#grid .card')].find(
      (card) => card.dataset.tool === requestedTool,
    );
    if (tile) tile.querySelector('.tile').click();
    else $('#notice').textContent = 'This Hub version does not offer the requested tool.';
  };
}
