import createClient from "openapi-fetch";
import type { paths } from "./schema";
import { sessionCoordinator } from "./session";

function problemCode(problem: unknown): string | undefined {
  if (
    typeof problem === "object" &&
    problem !== null &&
    "code" in problem &&
    typeof problem.code === "string"
  ) {
    return problem.code;
  }
  return undefined;
}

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
    if (response.status === 401 || response.status === 403) {
      const problem: unknown = await response.clone().json().catch(() => undefined);
      const code = problemCode(problem);
      const invalidSession =
        (response.status === 401 && (code === "auth.required" || code === "auth.identity_invalid")) ||
        (response.status === 403 && code === "auth.identity_inactive");
      if (invalidSession) {
        const invalidated = sessionCoordinator.invalidateIfCurrent(
          request.headers.get("X-SensorIQ-Session-Id") ?? undefined,
        );
        if (invalidated && code !== undefined) {
          window.dispatchEvent(
            new CustomEvent("sensoriq:session-problem", { detail: { code } }),
          );
        }
      }
    }
    return response;
  },
});
