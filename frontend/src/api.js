const BASE = "/api/v1";
const TIMEOUT_MS = 20_000;

export class ApiError extends Error {
  constructor({ status = 0, type = "", title = "", detail = "", errors = [], unreachable = false }) {
    super(detail || title || "Request failed");
    this.name = "ApiError";
    this.status = status;
    this.type = type;
    this.title = title;
    this.detail = detail;
    this.fields = errors;
    this.unreachable = unreachable;
  }
}

async function readJson(response) {
  try {
    return await response.json();
  } catch {
    return null;
  }
}

async function request(path, { method = "GET", body, headers = {}, signal } = {}) {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  let response;
  try {
    response = await fetch(BASE + path, {
      method,
      headers: {
        Accept: "application/json",
        ...(body ? { "Content-Type": "application/json" } : {}),
        ...headers,
      },
      body: body ? JSON.stringify(body) : undefined,
      signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    });
  } catch {
    throw new ApiError({ unreachable: true });
  }

  const data = await readJson(response);
  // Our API always answers in JSON. Anything else came from a proxy or a
  // half-started server, which for the reader means "not reachable".
  if (data === null) throw new ApiError({ status: response.status, unreachable: true });
  if (!response.ok) throw new ApiError({ ...data, status: response.status });
  return data;
}

const triagePath = (id) => `/triages/${encodeURIComponent(id)}`;

export const getOptions = (signal) => request("/options", { signal });

export const createTriage = (report, idempotencyKey) =>
  request("/triages", {
    method: "POST",
    body: { report },
    headers: { "Idempotency-Key": idempotencyKey },
  });

export const getTriage = (id, signal) => request(triagePath(id), { signal });

export const reviewTriage = (id, review) =>
  request(`${triagePath(id)}/reviews`, { method: "POST", body: review });

export const retryTriage = (id) =>
  request(`${triagePath(id)}/retry`, { method: "POST" });

export function listTriages({ status, cursor, limit = 20 }, signal) {
  const query = new URLSearchParams({ limit });
  if (status) query.set("status", status);
  if (cursor) query.set("cursor", cursor);
  return request(`/triages?${query}`, { signal });
}

export const getActions = (triageId, signal) =>
  request(`${triagePath(triageId)}/actions`, { signal });

const actionPath = (id) => `/actions/${encodeURIComponent(id)}`;

export const decideAction = ({ id, version }, decision) =>
  request(`${actionPath(id)}/decisions`, { method: "POST", body: { decision, version } });

export const retryAction = ({ id }) =>
  request(`${actionPath(id)}/retry`, { method: "POST" });
