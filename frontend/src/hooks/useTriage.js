import { useCallback, useEffect, useState } from "react";

import { getTriage } from "../api.js";
import { startPolling } from "../lib/polling.js";
import { isWorking } from "../lib/words.js";

const NOTHING_YET = { triage: null, error: null, reconnecting: false };

/** One triage, kept fresh while the server is still working on it. */
export function useTriage(id) {
  const [state, setState] = useState(NOTHING_YET);
  const [round, setRound] = useState(0);

  useEffect(() => {
    let loadedOnce = false;
    return startPolling({
      load: (signal) => getTriage(id, signal),
      keepGoing: (triage) => isWorking(triage.status),
      onData: (triage) => {
        loadedOnce = true;
        setState({ triage, error: null, reconnecting: false });
      },
      onError: (error) => {
        const worthRetrying =
          loadedOnce && (error.unreachable || error.status >= 500);
        setState((old) =>
          worthRetrying
            ? { ...old, reconnecting: true }
            : { triage: null, error, reconnecting: false },
        );
        return worthRetrying;
      },
    });
  }, [id, round]);

  const reload = useCallback(() => {
    setState(NOTHING_YET);
    setRound((n) => n + 1);
  }, []);

  /** Use an answer we already have, and start polling again if it needs it. */
  const replace = useCallback((triage) => {
    setState({ triage, error: null, reconnecting: false });
    if (isWorking(triage.status)) setRound((n) => n + 1);
  }, []);

  return { ...state, reload, replace };
}
