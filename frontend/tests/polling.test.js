import { beforeEach, describe, expect, it, vi } from "vitest";

import { startPolling } from "../src/lib/polling.js";

const running = { status: "running" };
const done = { status: "awaiting_review" };
const keepGoing = (data) => data.status === "running";

describe("startPolling", () => {
  beforeEach(() => vi.useFakeTimers());

  it("asks once a second and stops when the work is done", async () => {
    const load = vi.fn().mockResolvedValueOnce(running).mockResolvedValueOnce(running).mockResolvedValue(done);
    const onData = vi.fn();
    startPolling({ load, keepGoing, onData, onError: vi.fn() });

    await vi.advanceTimersByTimeAsync(999);
    expect(load).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1);
    expect(load).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(10_000);
    expect(load).toHaveBeenCalledTimes(3);
    expect(onData).toHaveBeenLastCalledWith(done);
  });

  it("stops for good and drops an answer that arrives late", async () => {
    let answer;
    const load = vi.fn(() => new Promise((resolve) => (answer = resolve)));
    const onData = vi.fn();
    const stop = startPolling({ load, keepGoing, onData, onError: vi.fn() });

    stop();
    answer(running);
    await vi.advanceTimersByTimeAsync(10_000);
    expect(load.mock.calls[0][0].aborted).toBe(true);
    expect(load).toHaveBeenCalledTimes(1);
    expect(onData).not.toHaveBeenCalled();
  });

  it("waits longer after each failure and only while asked to", async () => {
    const load = vi.fn().mockRejectedValue(new Error("offline"));
    const onError = vi.fn().mockReturnValueOnce(true).mockReturnValueOnce(true).mockReturnValue(false);
    startPolling({ load, keepGoing, onData: vi.fn(), onError });

    await vi.advanceTimersByTimeAsync(2000);
    expect(load).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(3999);
    expect(load).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(load).toHaveBeenCalledTimes(3);
  });
});
