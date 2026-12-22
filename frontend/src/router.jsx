import { useEffect, useRef, useSyncExternalStore } from "react";

const listeners = new Set();
let hasNavigated = false;
let shownPath = window.location.pathname;

function viewChanged() {
  // Let go of the old control so the new view can take focus (useViewFocus).
  // A new query on the same page, such as a filter, keeps its place.
  if (window.location.pathname !== shownPath) {
    shownPath = window.location.pathname;
    hasNavigated = true;
    document.activeElement?.blur();
  }
  listeners.forEach((listener) => listener());
}

window.addEventListener("popstate", viewChanged);

export function navigate(url) {
  const isNewPage = new URL(url, window.location.href).pathname !== shownPath;
  window.history.pushState(null, "", url);
  viewChanged();
  if (isNewPage) window.scrollTo({ top: 0, behavior: "instant" });
}

function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The current path and query, updated on every navigation. */
export function useUrl() {
  const url = useSyncExternalStore(
    subscribe,
    () => window.location.pathname + window.location.search,
  );
  return new URL(url, window.location.origin);
}

export function matchRoute(pathname) {
  const path = pathname.replace(/\/+$/, "") || "/";
  if (path === "/") return { name: "home" };
  if (path === "/inbox") return { name: "inbox" };
  const triage = path.match(/^\/triages\/([\w-]+)$/);
  if (triage) return { name: "triage", id: triage[1] };
  return { name: "not-found" };
}

export function Link({ to, onClick, ...props }) {
  function handleClick(event) {
    onClick?.(event);
    const opensElsewhere =
      event.metaKey || event.ctrlKey || event.shiftKey || event.altKey;
    if (event.defaultPrevented || event.button !== 0 || opensElsewhere) return;
    event.preventDefault();
    navigate(to);
  }
  return <a href={to} onClick={handleClick} {...props} />;
}

/**
 * Give the returned ref to the heading of a view. It takes focus when the view
 * appears or `viewKey` changes, but never pulls focus from a control in use.
 */
export function useViewFocus(viewKey) {
  const ref = useRef(null);
  const previousKey = useRef(null);

  useEffect(() => {
    const isFirst = previousKey.current === null;
    if (viewKey === null || previousKey.current === viewKey) return;
    previousKey.current = viewKey;
    if (isFirst && !hasNavigated) return;
    if (document.activeElement === document.body) {
      ref.current?.focus({ preventScroll: isFirst });
    }
  }, [viewKey]);

  return ref;
}
