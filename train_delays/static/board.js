// Swap in a fresh copy of the board every 30 seconds while the tab is visible.
async function refresh() {
  if (document.hidden) return;
  try {
    const response = await fetch(location.href);
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    const board = page.getElementById("board");
    if (board) document.getElementById("board").replaceWith(board);
  } catch {
    // Offline: keep the current board, whose "Updated" time shows its age.
  }
}
setInterval(refresh, 30_000);
document.addEventListener("visibilitychange", refresh);
