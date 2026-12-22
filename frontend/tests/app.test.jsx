import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import App from "../src/App.jsx";
import { SAMPLE_REPORTS } from "../src/samples.js";
import { connectMockApi, openPage } from "./helpers.js";

const CHECKOUT = SAMPLE_REPORTS[0].text;
const button = (name) => screen.findByRole("button", { name });
const reviewsIn = (calls) => calls.filter((call) => call.url.endsWith("/reviews"));

function openTriage(report, options) {
  const server = connectMockApi(options);
  const id = server.create(report);
  openPage(`/triages/${id}`);
  render(<App />);
  return { ...server, id, user: userEvent.setup() };
}

describe("sending a report", () => {
  it("goes from a sample to its own page and moves focus to the answer", async () => {
    const { calls } = connectMockApi();
    openPage("/");
    render(<App />);
    const user = userEvent.setup();

    await user.click(await button("A checkout that stopped taking orders"));
    await user.click(await button("Triage this bug"));

    const heading = await screen.findByRole("heading", { level: 1, name: /Checkout fails/ });
    expect(window.location.pathname).toMatch(/^\/triages\/tri_/);
    expect(document.activeElement).toBe(heading);
    expect(calls.find((call) => call.method === "POST").headers["idempotency-key"]).toBeTruthy();
  });

  it("keeps the text and reuses the key when the server cannot be reached", async () => {
    connectMockApi();
    const working = globalThis.fetch;
    const keys = [];
    let offline = true;
    vi.stubGlobal("fetch", (url, init) => {
      if (init.method !== "POST") return working(url, init);
      keys.push(init.headers["Idempotency-Key"]);
      if (offline) return Promise.reject(new TypeError("Failed to fetch"));
      return working(url, init);
    });
    openPage("/");
    render(<App />);
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText("What went wrong?"), "It is slow");
    await user.click(await button("Triage this bug"));
    expect((await screen.findByRole("alert")).textContent).toMatch(/server is not answering/);
    expect(screen.getByLabelText("What went wrong?").value).toBe("It is slow");

    offline = false;
    await user.click(await button("Triage this bug"));
    await screen.findByRole("heading", { level: 1, name: "It is slow" });
    expect(keys[0]).toBe(keys[1]);
  });

  it("asks for a report when the box is empty", async () => {
    const { calls } = connectMockApi();
    openPage("/");
    render(<App />);
    await userEvent.click(await button("Triage this bug"));
    expect(document.activeElement).toBe(screen.getByLabelText("What went wrong?"));
    expect(calls.some((call) => call.method === "POST")).toBe(false);
  });
});

describe("live progress", () => {
  it("polls while the triage runs, then stops, and stops on leaving", async () => {
    vi.useFakeTimers();
    const { calls, id } = openTriage(CHECKOUT, { stepMs: 1000 });
    const loads = () => calls.filter((call) => call.url.endsWith(id)).length;

    await act(() => vi.advanceTimersByTimeAsync(1600));
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Reading your report");
    expect(loads()).toBe(2);

    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(screen.getByRole("heading", { level: 1 }).textContent).toMatch(/Checkout fails/);
    const finalCount = loads();
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(loads()).toBe(finalCount);
  });

  it("stops polling when the page is left", async () => {
    vi.useFakeTimers();
    const { calls, id } = openTriage(CHECKOUT, { stepMs: 60_000 });
    await act(() => vi.advanceTimersByTimeAsync(1100));
    act(() => openPage("/inbox"));
    const count = calls.filter((call) => call.url.endsWith(id)).length;
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(calls.filter((call) => call.url.endsWith(id)).length).toBe(count);
  });
});

describe("evidence", () => {
  it("lights up the exact words behind a finding", async () => {
    const { user } = openTriage(CHECKOUT);
    const urgency = (await screen.findByRole("heading", { name: "How urgent is it?" })).closest("section");
    await user.click(within(urgency).getByRole("button", { name: "Show the words behind this" }));

    const lit = [...document.querySelectorAll("mark[data-active]")].map((mark) => mark.textContent);
    expect(lit.join("")).toBe("About 30% of checkout attempts are failing according to the dashboard");
  });

  it("shows report markup as plain text", async () => {
    openTriage("<img src=x onerror=alert(1)> the page is blank");
    const region = await screen.findByRole("region", { name: "The original report" });
    expect(region.textContent).toContain("<img src=x onerror=alert(1)>");
    expect(region.querySelector("img")).toBeNull();
  });
});

describe("review", () => {
  it("approves with a corrected urgency", async () => {
    const { calls, user } = openTriage(CHECKOUT);
    await user.click(await button("Change the urgency"));
    await user.click(screen.getByRole("radio", { name: /Critical/ }));
    await user.click(await button("Approve with changes"));

    await screen.findByRole("heading", { name: "Approved, nice work" });
    expect(reviewsIn(calls)[0].body).toEqual({
      decision: "approve",
      version: 3,
      feedback: null,
      corrections: { severity: "critical" },
    });
    expect(screen.getByText("Corrected by a reviewer.")).toBeTruthy();
  });

  it("says so when no team could be told, and lets the reviewer pick one", async () => {
    const { calls, user } = openTriage("It is slow");
    await screen.findByText(/does not say enough to tell which team/);
    await user.click(await button("Change the team or parts"));
    await user.selectOptions(screen.getByLabelText("Which team should take it?"), "web");
    await user.click(await button("Approve with changes"));

    await screen.findByText(/This one belongs to Web/);
    expect(reviewsIn(calls)[0].body.corrections).toEqual({ team: "web" });
  });

  it("can be approved without a team", async () => {
    const { calls, user } = openTriage("It is slow");
    await user.click(await button("Approve"));
    await screen.findByText(/No team has been picked/);
    expect(reviewsIn(calls)[0].body.corrections).toBeNull();
  });

  it("needs a note to send it back, then works on it again", async () => {
    const { calls, user } = openTriage(CHECKOUT);
    await user.click(await button("Send back"));
    expect(reviewsIn(calls)).toHaveLength(0);
    expect(document.activeElement).toBe(screen.getByLabelText("A note, if you have one"));

    await user.keyboard("Look at saved cards");
    await user.click(await button("Send back"));
    await screen.findByText(/Look into the reviewer's point: Look at saved cards/);
    expect(screen.getByLabelText("A note, if you have one").value).toBe("");
  });

  it("asks before rejecting", async () => {
    const { calls, user } = openTriage(CHECKOUT);
    await user.click(await button("Reject"));
    expect(reviewsIn(calls)).toHaveLength(0);
    await user.click(await button("Yes, reject it"));
    await screen.findByRole("heading", { name: "Rejected and put away" });
  });

  it("reloads after a 409, keeps the note, and sends the new version next time", async () => {
    const { calls, user } = openTriage(`${CHECKOUT} [stale]`);
    await user.type(await screen.findByLabelText("A note, if you have one"), "Check the config");
    await user.click(await button("Approve"));

    await screen.findByText("This triage changed while you were reading");
    expect(screen.getByText(/Someone else sent this back once already/)).toBeTruthy();
    expect(screen.getByLabelText("A note, if you have one").value).toBe("Check the config");

    await user.click(await button("Approve"));
    await screen.findByRole("heading", { name: "Approved, nice work" });
    expect(reviewsIn(calls).map((call) => call.body.version)).toEqual([3, 5]);
  });

  it("shows the unsent note when someone else has already decided", async () => {
    const { api, id, user } = openTriage(CHECKOUT);
    await user.type(await screen.findByLabelText("A note, if you have one"), "Wait for me");
    api.handle({
      method: "POST",
      url: `/api/v1/triages/${id}/reviews`,
      body: { decision: "reject", version: 3, feedback: null, corrections: null },
    });
    await user.click(await button("Approve"));

    await screen.findByRole("heading", { name: "Rejected and put away" });
    expect(screen.getByText("Wait for me")).toBeTruthy();
  });

  it("keeps the note when saving fails", async () => {
    const { user } = openTriage(CHECKOUT);
    await user.type(await screen.findByLabelText("A note, if you have one"), "Keep me");
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
    await user.click(await button("Approve"));

    await screen.findByRole("alert");
    expect(screen.getByLabelText("A note, if you have one").value).toBe("Keep me");
  });
});

describe("when things go wrong", () => {
  it("offers a retry after a failed run", async () => {
    const { user } = openTriage(`${CHECKOUT} [fail]`);
    await screen.findByRole("heading", { name: "This one did not finish" });
    expect(screen.getByText(/did not answer in time/)).toBeTruthy();
    await user.click(await button("Try again"));
    await screen.findByRole("heading", { level: 1, name: /Checkout fails/ });
  });

  it("explains a missing triage", async () => {
    connectMockApi();
    openPage("/triages/tri_gone");
    render(<App />);
    await screen.findByRole("heading", { name: "This triage is not here" });
  });

  it("explains an unreachable server and recovers", async () => {
    const { create } = connectMockApi();
    const working = globalThis.fetch;
    vi.stubGlobal("fetch", async () => new Response("Bad gateway", { status: 502 }));
    openPage(`/triages/${create(CHECKOUT)}`);
    render(<App />);
    await screen.findByRole("heading", { name: "The server is not answering" });

    vi.stubGlobal("fetch", working);
    await userEvent.click(await button("Try again"));
    await screen.findByRole("heading", { level: 1, name: /Checkout fails/ });
  });
});

describe("inbox", () => {
  it("is kind when empty", async () => {
    connectMockApi();
    openPage("/inbox");
    render(<App />);
    await screen.findByRole("heading", { name: "A quiet inbox" });
  });

  it("loads more and filters, with the filter in the address", async () => {
    connectMockApi({ empty: false });
    openPage("/inbox");
    render(<App />);
    const user = userEvent.setup();
    const list = async () => within((await screen.findAllByRole("list")).at(-1)).getAllByRole("listitem");

    await button("Show more");
    expect(await list()).toHaveLength(20);
    await user.click(await button("Show more"));
    await waitFor(async () => expect(await list()).toHaveLength(25));

    const filter = screen.getByRole("link", { name: "Approved" });
    await user.click(filter);
    await waitFor(async () => expect(await list()).toHaveLength(6));
    expect(window.location.search).toBe("?status=approved");
    expect(document.activeElement).toBe(filter);

    act(() => window.history.back());
    await waitFor(async () => expect(await list()).toHaveLength(20));
  });
});
