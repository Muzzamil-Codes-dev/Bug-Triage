import { useCallback, useEffect, useRef, useState } from "react";

import { listTriages } from "../api.js";

const EMPTY = { items: null, cursor: null, loading: true, error: null };

/** One filtered list of triages that grows a page at a time. */
export function useInbox(status) {
  const [state, setState] = useState(EMPTY);
  const request = useRef(null);

  const load = useCallback(
    (cursor) => {
      const controller = new AbortController();
      request.current?.abort();
      request.current = controller;
      setState((old) => ({ ...old, loading: true, error: null }));

      return listTriages({ status, cursor }, controller.signal)
        .then((page) => {
          setState((old) => {
            const known = cursor ? old.items : [];
            const ids = new Set(known.map((item) => item.id));
            // A new report can shift the pages, so the same one may come twice.
            const fresh = page.items.filter((item) => !ids.has(item.id));
            return {
              items: [...known, ...fresh],
              cursor: page.next_cursor,
              loading: false,
              error: null,
            };
          });
        })
        .catch((error) => {
          if (controller.signal.aborted) return;
          setState((old) => ({ ...old, loading: false, error }));
        });
    },
    [status],
  );

  useEffect(() => {
    load(null);
    return () => request.current?.abort();
  }, [load]);

  // With no page loaded yet the cursor is null, so this also retries the first.
  return { ...state, loadMore: () => load(state.cursor) };
}
