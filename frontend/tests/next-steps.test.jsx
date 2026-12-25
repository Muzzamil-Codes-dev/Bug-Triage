import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import App from "../src/App.jsx";
import { ANNOUNCER_ID } from "../src/lib/announce.js";
import { SAMPLE_REPORTS } from "../src/samples.js";
import { approveTriage, connectMockApi, openPage } from "./helpers.js";

const [CHECKOUT, , FOOTER] = SAMPLE_REPORTS.map((sample) => sample.text);
const decisionsIn = (calls) => calls.filter((call) => call.url.endsWith("/decisions"));
const spoken = () => document.getElementById(ANNOUNCER_ID).textContent;

const heading = (name) => screen.findByRole("heading", { level: 3, name });
const step = async (name) => within((await heading(name)).closest("li"));

function openApproved(report, options) {
  const server = connectMockApi(options);
  const id = server.create(report);
  approveTriage(server.api, id);
  openPage(`/triages/${id}`);
  render(<App />);
  return { ...server, id, user: userEvent.setup() };
}

describe("what happens next", () => {
  it("appears after an approval and shows what will be sent", async () => {
    const { create } = connectMockApi();
    openPage(`/triages/${create(CHECKOUT)}`);
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Approve" }));

    await screen.findByRole("heading", { level: 2, name: "What happens next" });
    const ticket = await step("Open a ticket");
    expect(ticket.getByText("Needs your OK")).toBeTruthy();
    expect(ticket.getByText(/a person checks it first/)).toBeTruthy();
    expect(ticket.getByText("What will be sent").closest("details").open).toBe(true);
    expect(ticket.getByText("Checkout fails with HTTP 500 after v2.14")).toBeTruthy();
  });

  it("is not shown for a rejected triage", async () => {
    const { api, calls, create } = connectMockApi();
    const id = create(CHECKOUT);
    api.handle({ method: "GET", url: `/api/v1/triages/${id}` });
    api.handle({ method: "POST", url: `/api/v1/triages/${id}/reviews`, body: { decision: "reject", version: 3 } });
    openPage(`/triages/${id}`);
    render(<App />);
    await screen.findByRole("heading", { name: "Rejected and put away" });
    expect(screen.queryByRole("heading", { name: "What happens next" })).toBeNull();
    expect(calls.some((call) => call.url.endsWith("/actions"))).toBe(false);
  });

  it("sends one approval on a double click, keeps focus close and says what happened", async () => {
    const { calls, user } = openApproved(CHECKOUT);
    const ticket = await step("Open a ticket");
    await user.dblClick(ticket.getByRole("button", { name: "Yes, open it" }));

    await waitFor(() => expect(ticket.getByText("Done")).toBeTruthy());
    expect(decisionsIn(calls).map((call) => call.body)).toEqual([{ decision: "approve", version: 1 }]);
    expect(ticket.getByText("Ticket PT-1")).toBeTruthy();
    expect(document.activeElement).toBe(await heading("Open a ticket"));
    expect(spoken()).toBe("Open a ticket: done.");
  });

  it("holds the alert until its ticket is done", async () => {
    const { user } = openApproved(CHECKOUT);
    const alert = await step("Let the team know it is urgent");
    expect(alert.queryByRole("button", { name: "Yes, let them know" })).toBeNull();
    expect(alert.getByText("You can approve this once the ticket is done.")).toBeTruthy();

    await user.click((await step("Open a ticket")).getByRole("button", { name: "Yes, open it" }));
    await user.click(await alert.findByRole("button", { name: "Yes, let them know" }));
    await waitFor(() => expect(alert.getByText("Done")).toBeTruthy());
  });

  it("asks before leaving a ticket out, and the alert goes with it", async () => {
    const { calls, user } = openApproved(CHECKOUT);
    const ticket = await step("Open a ticket");
    await user.click(ticket.getByRole("button", { name: "Leave it out" }));
    expect(decisionsIn(calls)).toHaveLength(0);
    expect(document.activeElement).toBe(ticket.getByRole("button", { name: "Yes, leave it out" }));

    expect(ticket.getByText(/The message to the team goes with it/)).toBeTruthy();

    await user.click(ticket.getByRole("button", { name: "Go back" }));
    expect(document.activeElement).toBe(ticket.getByRole("button", { name: "Leave it out" }));

    await user.keyboard("{Enter}");
    await user.keyboard("{Enter}");
    const alert = await step("Let the team know it is urgent");
    await waitFor(() => expect(alert.getByText("Left out", { selector: ".status" })).toBeTruthy());
    expect(ticket.getByText("Left out", { selector: ".status" })).toBeTruthy();
    expect(decisionsIn(calls)).toHaveLength(1);
  });

  it("loads the latest and explains when someone else was first", async () => {
    const { calls, user } = openApproved(`${CHECKOUT} [ticket-stale]`);
    const ticket = await step("Open a ticket");
    await user.click(ticket.getByRole("button", { name: "Yes, open it" }));

    await ticket.findByText("This step changed while you were reading");
    expect(ticket.getByText("Someone else had a look at this just now.")).toBeTruthy();
    expect(spoken()).toMatch(/Your choice was not saved/);

    await user.click(ticket.getByRole("button", { name: "Yes, open it" }));
    await waitFor(() => expect(ticket.getByText("Done")).toBeTruthy());
    expect(ticket.queryByText("This step changed while you were reading")).toBeNull();
    expect(decisionsIn(calls).map((call) => call.body.version)).toEqual([1, 2]);
  });

  it("moves focus and explains when someone else already said yes", async () => {
    const { api, id, user } = openApproved(CHECKOUT);
    const ticket = await step("Open a ticket");
    const [item] = api.handle({ method: "GET", url: `/api/v1/triages/${id}/actions` }).body.items;
    api.handle({
      method: "POST",
      url: `/api/v1/actions/${item.id}/decisions`,
      body: { decision: "approve", version: 1 },
    });
    await user.click(ticket.getByRole("button", { name: "Yes, open it" }));

    await ticket.findByText("This step changed while you were reading");
    expect(document.activeElement).toBe(await heading("Open a ticket"));
  });

  it("shows why a step did not work and tries again", async () => {
    const { calls, user } = openApproved(`${FOOTER} [ticket-fail]`);
    const ticket = await step("Open a ticket");
    expect(ticket.getByText("Did not work", { selector: ".status" })).toBeTruthy();
    expect(ticket.getByText("The ticket system did not answer in time.", { selector: ".field-problem" })).toBeTruthy();

    await user.click(ticket.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(ticket.getByText("Done")).toBeTruthy());
    expect(calls.filter((call) => call.url.endsWith("/retry"))).toHaveLength(1);
    expect(ticket.getByText("Tried again by a person")).toBeTruthy();
    expect(document.activeElement).toBe(await heading("Open a ticket"));
  });

  it("keeps the choice open when the server cannot be reached", async () => {
    const { user } = openApproved(CHECKOUT);
    const ticket = await step("Open a ticket");
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
    await user.click(ticket.getByRole("button", { name: "Yes, open it" }));
    expect((await ticket.findByRole("alert")).textContent).toMatch(/server is not answering/);
    expect(ticket.getByRole("button", { name: "Yes, open it" }).getAttribute("aria-disabled")).toBe("false");
  });

  it("offers another try when the steps do not load", async () => {
    const server = connectMockApi();
    const id = server.create(FOOTER);
    approveTriage(server.api, id);
    const working = globalThis.fetch;
    vi.stubGlobal("fetch", (url, init) =>
      url.endsWith("/actions") ? Promise.reject(new TypeError("Failed to fetch")) : working(url, init),
    );
    openPage(`/triages/${id}`);
    render(<App />);
    await screen.findByRole("alert");
    vi.stubGlobal("fetch", working);
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    await heading("Open a ticket");
  });

  it("is calm about a triage with no steps", async () => {
    const { api } = connectMockApi({ empty: false });
    const { items } = api.handle({ method: "GET", url: "/api/v1/triages?status=approved" }).body;
    openPage(`/triages/${items[0].id}`);
    render(<App />);
    await screen.findByText(/Nothing was planned for this one/);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows ticket text as text, never as HTML", async () => {
    openApproved("<img src=x onerror=alert(1)> **the page** is blank");
    const ticket = await step("Open a ticket");
    const preview = ticket.getByText("What will be sent").closest("details");
    expect(preview.textContent).toContain("<img src=x onerror=alert(1)> **the page** is blank");
    expect(document.querySelector("main img")).toBeNull();
  });

  it.each([
    ["https://example.test/issues/7", 1],
    ["javascript:alert(1)", 0],
    [null, 0],
  ])("with the ticket address %s it shows %i links", async (url, links) => {
    const { api, create } = connectMockApi();
    const working = globalThis.fetch;
    const id = create(FOOTER);
    approveTriage(api, id);
    vi.stubGlobal("fetch", async (address, init) => {
      const response = await working(address, init);
      if (!address.endsWith("/actions")) return response;
      const body = await response.json();
      body.items[0].ticket = { ref: "#7", url };
      return new Response(JSON.stringify(body), { status: 200 });
    });
    openPage(`/triages/${id}`);
    render(<App />);
    const ticket = await step("Open a ticket");
    expect(ticket.getByText("Ticket #7")).toBeTruthy();
    expect(ticket.queryAllByRole("link", { name: "Ticket #7" })).toHaveLength(links);
  });
});
