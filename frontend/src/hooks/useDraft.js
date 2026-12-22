import { useCallback, useState } from "react";

function read(key, empty) {
  try {
    return JSON.parse(sessionStorage.getItem(key)) ?? empty;
  } catch {
    return empty;
  }
}

function write(key, value) {
  try {
    if (value === null) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Storage can be full or blocked. The draft then lives only on this page.
  }
}

/** State that survives a reload or a wrong turn, for this browser tab only. */
export function useDraft(key, empty) {
  const [draft, setDraft] = useState(() => read(key, empty));

  const update = useCallback(
    (value) => {
      setDraft(value);
      write(key, value);
    },
    [key],
  );
  const clear = useCallback(() => {
    setDraft(empty);
    write(key, null);
  }, [key, empty]);

  return [draft, update, clear];
}
