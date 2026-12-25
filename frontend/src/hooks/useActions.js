import { useCallback, useEffect, useRef, useState } from "react";

import { decideAction, getActions, retryAction } from "../api.js";
import { describeProgress, isActive } from "../lib/actions.js";
import { announce } from "../lib/announce.js";
import { startPolling } from "../lib/polling.js";

const NOTHING_YET = { items: null, tracker: null, error: null, reconnecting: false };
const STALE_WORDS = "This step changed while you were reading. Your choice was not saved.";

/** What happens after an approval, kept fresh only while something is moving. */
export function useActions(triageId) {
  const [state, setState] = useState(NOTHING_YET);
  const [round, setRound] = useState(0);
  // Per action id: what is being sent, and what went wrong the last time.
  const [busy, setBusy] = useState({});
  const [problems, setProblems] = useState({});
  const sending = useRef(new Set());
  const shown = useRef(null);

  const show = useCallback((data, news = "") => {
    const message = [news, describeProgress(shown.current, data.items)].filter(Boolean).join(" ");
    shown.current = data.items;
    setState((old) => ({ ...old, ...data, error: null, reconnecting: false }));
    if (message) announce(message);
  }, []);

  useEffect(
    () =>
      startPolling({
        load: (signal) => getActions(triageId, signal),
        keepGoing: ({ items }) => items.some(isActive),
        onData: (data) => show(data),
        onError: (error) => {
          const worthRetrying =
            shown.current !== null && (error.unreachable || error.status >= 500);
          setState((old) => ({ ...old, ...(worthRetrying ? { reconnecting: true } : { error }) }));
          return worthRetrying;
        },
      }),
    [triageId, round, show],
  );

  const refresh = useCallback(() => {
    setState((old) => ({ ...old, error: null }));
    setRound((n) => n + 1);
  }, []);

  async function act(action, name, call) {
    const { id } = action;
    // A ref, because a second click can come before the page has drawn again.
    if (sending.current.has(id)) return;
    sending.current.add(id);
    setBusy((old) => ({ ...old, [id]: name }));
    setProblems((old) => ({ ...old, [id]: null }));
    const fail = (problem) => setProblems((old) => ({ ...old, [id]: problem }));
    try {
      const updated = await call();
      const items = shown.current.map((item) => (item.id === id ? updated : item));
      show({ items });
      // One choice can change the other steps too, so look at all of them.
      refresh();
    } catch (error) {
      if (error.status !== 409) {
        fail({ error });
        return;
      }
      try {
        const latest = await getActions(triageId);
        fail({ stale: true });
        show(latest, STALE_WORDS);
        if (latest.items.some(isActive)) refresh();
      } catch (reloadError) {
        fail({ error: reloadError });
      }
    } finally {
      sending.current.delete(id);
      setBusy((old) => ({ ...old, [id]: null }));
    }
  }

  return {
    ...state,
    busy,
    problems,
    reload: refresh,
    decide: (action, decision) => act(action, decision, () => decideAction(action, decision)),
    retry: (action) => act(action, "retry", () => retryAction(action)),
  };
}
