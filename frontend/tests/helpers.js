import { vi } from "vitest";

import { createMockApi } from "../mock/server.js";
import { navigate } from "../src/router.jsx";

/** Send the app's fetch calls to the mock API and keep a list of them. */
export function connectMockApi(options) {
  const api = createMockApi({ stepMs: 0, empty: true, ...options });
  const calls = [];

  vi.stubGlobal("fetch", async (url, { method = "GET", headers = {}, body } = {}) => {
    const lowerCase = Object.fromEntries(
      Object.entries(headers).map(([name, value]) => [name.toLowerCase(), value]),
    );
    const sent = body ? JSON.parse(body) : null;
    calls.push({ method, url, body: sent, headers: lowerCase });
    const answer = api.handle({ method, url, headers: lowerCase, body: sent });
    return new Response(JSON.stringify(answer.body), { status: answer.status });
  });

  const create = (report) =>
    api.handle({ method: "POST", url: "/api/v1/triages", body: { report } }).body.id;

  return { api, calls, create };
}

export const openPage = (path) => navigate(path);
