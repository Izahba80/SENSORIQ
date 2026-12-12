import { api } from "./client";
import { createLaunchTokenExchanger } from "./bootstrap-core.mjs";

const exchangeLaunchTokenOnce = createLaunchTokenExchanger({
  readHash: () => window.location.hash,
  clearHash: () => {
    window.history.replaceState(
      window.history.state,
      "",
      `${window.location.pathname}${window.location.search}`,
    );
  },
  exchange: async (token) => {
    const { error } = await api.POST("/api/v1/local/session", {
      body: { token },
    });
    if (error) throw new Error("auth.launch_invalid");
  },
});

export function exchangeLaunchToken(): Promise<void> {
  return exchangeLaunchTokenOnce();
}
