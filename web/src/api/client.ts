import createClient from "openapi-fetch";
import type { paths } from "./schema";
import { sessionCoordinator } from "./session";

export const api = createClient<paths>({
  baseUrl: window.location.origin,
  credentials: "same-origin",
});

api.use({
  onResponse: async ({ response }) => {
    sessionCoordinator.observeResponse(response);
    if (response.status === 401) {
      const problem: unknown = await response.clone().json().catch(() => undefined);
      if (
        typeof problem === "object" &&
        problem !== null &&
        "code" in problem &&
        problem.code === "auth.required"
      ) {
        sessionCoordinator.invalidate();
      }
    }
    return response;
  },
});
