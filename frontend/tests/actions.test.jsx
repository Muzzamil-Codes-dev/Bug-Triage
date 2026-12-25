import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useActions } from "../src/hooks/useActions.js";
import { SAMPLE_REPORTS } from "../src/samples.js";
import { approveTriage, connectMockApi } from "./helpers.js";

const [CHECKOUT, , FOOTER] = SAMPLE_REPORTS.map((sample) => sample.text);
const listsIn = (calls) => calls.filter((call) => call.url.endsWith("/actions"));
const wait = (ms) => act(() => vi.advanceTimersByTimeAsync(ms));

describe("the mock follows the contract", () => {
  const setUp = (report) => {
    const server = connectMockApi();
    const id = server.create(report);
    approveTriage(server.api, id);
    const get = () => server.api.handle({ method: "GET", url: `/api/v1/triages/${id}/actions` }).body.items;
    const post = (path, body) => server.api.handle({ method: "POST", url: `/api/v1/actions/${path}`, body });
    return { ...server, id, get, post };
  };

  it("runs a small ticket alone and makes an urgent one wait, with an alert", () => {
    expect(setUp(FOOTER).get()).toMatchObject([{ kind: "create_ticket", status: "done", ticket: { ref: "PT-1" } }]);
    expect(setUp(CHECKOUT).get()).toMatchObject([
      { kind: "create_ticket", status: "waiting", ticket: null },
      { kind: "alert_team", status: "waiting" },
    ]);
  });

  it("adds to the ticket of an earlier report", () => {
    const { api, create, get } = setUp(FOOTER);
    get();
    const id = create("[seen] The footer again");
    approveTriage(api, id);
    const { items } = api.handle({ method: "GET", url: `/api/v1/triages/${id}/actions` }).body;
    expect(items).toMatchObject([{ kind: "comment_on_ticket", ticket: { ref: "PT-1" } }]);
  });

  it("refuses a stale version, an early alert, and a retry of something that did not fail", () => {
    const { get, post } = setUp(CHECKOUT);
    const [ticket, alert] = get();
    const approve = (item, version) => post(`${item.id}/decisions`, { decision: "approve", version });
    expect(approve(ticket, 99).status).toBe(409);
    expect(approve(alert, alert.version).status).toBe(409);
    expect(post(`${ticket.id}/retry`).status).toBe(409);
    expect(post("act_gone/retry").status).toBe(404);
    expect(post(`${ticket.id}/decisions`, { decision: "maybe", version: 1 }).status).toBe(422);
    expect(approve(ticket, ticket.version).status).toBe(201);
  });
});

describe("useActions", () => {
  beforeEach(() => vi.useFakeTimers());

  function openHook(report) {
    const server = connectMockApi({ stepMs: 1000 });
    const id = server.create(report);
    vi.advanceTimersByTime(60_000);
    approveTriage(server.api, id);
    return { ...server, id, ...renderHook(() => useActions(id)) };
  }

  it("asks again only while something is queued or running", async () => {
    const { calls, result } = openHook(FOOTER);
    await wait(0);
    expect(result.current.items[0].status).toBe("queued");
    await wait(5000);
    expect(result.current.items[0].status).toBe("done");
    const count = listsIn(calls).length;
    expect(count).toBeGreaterThan(1);
    await wait(30_000);
    expect(listsIn(calls)).toHaveLength(count);
  });

  it("does not poll while it waits for a person, and starts again after a yes", async () => {
    const { calls, result } = openHook(CHECKOUT);
    await wait(30_000);
    expect(listsIn(calls)).toHaveLength(1);

    await act(async () => result.current.decide(result.current.items[0], "approve"));
    await wait(5000);
    expect(result.current.items[0].status).toBe("done");
    const count = listsIn(calls).length;
    await wait(30_000);
    expect(listsIn(calls)).toHaveLength(count);
  });

  it("stops when the page is left", async () => {
    const { calls, unmount } = openHook(FOOTER);
    await wait(0);
    unmount();
    await wait(30_000);
    expect(listsIn(calls)).toHaveLength(1);
  });

  it("keeps the list on screen when the server goes quiet, then catches up", async () => {
    const { result } = openHook(FOOTER);
    await wait(0);
    const working = globalThis.fetch;
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
    await wait(1000);
    expect(result.current).toMatchObject({ reconnecting: true, error: null });
    expect(result.current.items).toHaveLength(1);

    vi.stubGlobal("fetch", working);
    await wait(10_000);
    expect(result.current.reconnecting).toBe(false);
    expect(result.current.items[0].status).toBe("done");
  });

  it("sends one decision even when asked twice at once", async () => {
    const { calls, result } = openHook(CHECKOUT);
    await wait(0);
    const [ticket] = result.current.items;
    await act(async () => {
      result.current.decide(ticket, "approve");
      result.current.decide(ticket, "approve");
    });
    expect(calls.filter((call) => call.url.endsWith("/decisions"))).toHaveLength(1);
  });
});
