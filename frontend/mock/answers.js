/** Answers in the shape the API gives them. */
export const json = (status, body, headers = {}) => ({ status, body, headers });

export const problem = (status, type, title, detail, extra = {}) =>
  json(status, { type: `/problems/${type}`, title, status, detail, ...extra });

export const invalid = (field, message) =>
  problem(422, "validation", "Check the request", message, { errors: [{ field, message }] });

export const notFound = (what = "triage") =>
  problem(404, "not-found", "Not found", `There is no ${what} with this id.`);
