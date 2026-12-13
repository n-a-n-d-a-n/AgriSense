// Let Streamlit handle page and query changes in the current session, using
// the same route it handles for Back/Forward. Keep native modified link clicks.
function isPrimaryClick(event) {
  return !event.defaultPrevented && event.button === 0 && !event.metaKey &&
    !event.ctrlKey && !event.shiftKey && !event.altKey;
}

function visitAppPage(event, link) {
  event.preventDefault();
  if (link.href === location.href) return;
  history.pushState({}, "", link.href);
  window.dispatchEvent(new PopStateEvent("popstate", { state: history.state }));
}
