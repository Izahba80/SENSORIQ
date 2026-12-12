import createClient from "openapi-fetch";
import type { paths } from "./schema";
import { sessionCoordinator } from "./session";

export const api = createClient<paths>({
  baseUrl: window.location.origin,
  credentials: "same-origin",
});

api.use({
  onRequest: ({ request }) => {
    const sessionId = sessionCoordinator.getSessionId();
    if (sessionId !== undefined) request.headers.set("X-SensorIQ-Session-Id", sessionId);
    return request;
  },
  onResponse: async ({ request, response }) => {
    sessionCoordinator.observeResponse(response);
    if (response.status === 401) {
      const problem: unknown = await response.clone().json().catch(() => undefined);
      if (
        typeof problem === "object" &&
        problem !== null &&
        "code" in problem &&
        problem.code === "auth.required"
      ) {
        sessionCoordinator.invalidateIfCurrent(
          request.headers.get("X-SensorIQ-Session-Id") ?? undefined,
        );
      }
    }
    return response;
  },
});
