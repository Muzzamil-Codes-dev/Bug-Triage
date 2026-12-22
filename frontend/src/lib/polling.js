/**
 * Load now, then again after each answer for as long as `keepGoing` says so.
 *
 * `onError` returns true to try again; repeated failures wait longer each
 * time. Returns a function that stops the polling and drops any late answer.
 */
export function startPolling({
  load,
  keepGoing,
  onData,
  onError,
  interval = 1000,
  maxInterval = 8000,
}) {
  const controller = new AbortController();
  const { signal } = controller;
  let timer;
  let failures = 0;

  async function tick() {
    try {
      const data = await load(signal);
      if (signal.aborted) return;
      failures = 0;
      onData(data);
      if (keepGoing(data)) timer = setTimeout(tick, interval);
    } catch (error) {
      if (signal.aborted) return;
      failures += 1;
      if (onError(error)) {
        timer = setTimeout(tick, Math.min(interval * 2 ** failures, maxInterval));
      }
    }
  }

  tick();

  return () => {
    controller.abort();
    clearTimeout(timer);
  };
}
