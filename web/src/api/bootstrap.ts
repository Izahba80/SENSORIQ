import { api } from "./client";

export async function exchangeLaunchToken(): Promise<void> {
  const parameters = new URLSearchParams(window.location.hash.slice(1));
  const token = parameters.get("launch");
  if (token === null) return;

  window.history.replaceState(
    window.history.state,
    "",
    `${window.location.pathname}${window.location.search}`,
  );
  const { error } = await api.POST("/api/v1/local/session", {
    body: { token },
  });
  if (error) throw new Error("auth.launch_invalid");
}
