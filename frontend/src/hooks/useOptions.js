import { useCallback, useEffect, useState } from "react";

import { getOptions } from "../api.js";

/** Severities, teams and limits. `failed` lets the page offer another try. */
export function useOptions() {
  const [options, setOptions] = useState(null);
  const [failed, setFailed] = useState(false);
  const [round, setRound] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    getOptions(controller.signal)
      .then(setOptions)
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [round]);

  const reload = useCallback(() => {
    setFailed(false);
    setRound((n) => n + 1);
  }, []);

  return { options, failed, reload };
}
