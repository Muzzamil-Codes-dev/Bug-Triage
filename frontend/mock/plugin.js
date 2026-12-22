import { createMockApi } from "./server.js";

async function readBody(request) {
  let text = "";
  for await (const chunk of request) text += chunk;
  return text ? JSON.parse(text) : null;
}

/** Answers /api from memory. Start with MOCK_EMPTY=1 for an empty inbox. */
export function mockApiPlugin() {
  const api = createMockApi({ empty: process.env.MOCK_EMPTY === "1" });
  return {
    name: "bug-triage-mock-api",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use("/api", async (request, response) => {
        const answer = api.handle({
          method: request.method,
          url: request.originalUrl,
          headers: request.headers,
          body: await readBody(request),
        });
        const type = answer.status >= 400 ? "application/problem+json" : "application/json";
        response.writeHead(answer.status, { "Content-Type": type, ...answer.headers });
        response.end(JSON.stringify(answer.body));
      });
    },
  };
}
