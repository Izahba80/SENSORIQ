import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "./api/client";
import { exchangeLaunchToken } from "./api/bootstrap";
import { sessionCoordinator } from "./api/session";
import type { components } from "./api/schema";
import { SessionNotice } from "./api/session-notice.mjs";

type Theme = "light" | "dark";
type Workspace = components["schemas"]["WorkspaceResponse"];

const PROBLEM_TRANSLATION_KEYS: Record<string, string> = {
  "auth.required": "session.required",
  "auth.identity_invalid": "session.identityInvalid",
  "auth.identity_inactive": "session.identityInactive",
  "storage.temporarily_unavailable": "workspaces.storageUnavailable",
  "session.logoutFailed": "session.logoutFailed",
};

function problemCode(error: unknown): string | undefined {
  if (
    typeof error === "object" &&
    error !== null &&
    "code" in error &&
    typeof error.code === "string"
  ) {
    return error.code;
  }
  return undefined;
}

function App() {
  const { t, i18n } = useTranslation();
  const [theme, setTheme] = useState<Theme>(() =>
    window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light",
  );
  const [session, setSession] = useState<"opening" | "ready" | "failed" | "closed">("opening");
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorCode, setErrorCode] = useState<string>();
  const [workspaceRetry, setWorkspaceRetry] = useState(0);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  useEffect(() => {
    document.documentElement.lang = i18n.resolvedLanguage ?? "fr";
  }, [i18n.resolvedLanguage]);

  useEffect(() => {
    let active = true;
    void exchangeLaunchToken()
      .then(() => {
        if (active) setSession("ready");
      })
      .catch(() => {
        if (active) {
          setSession("failed");
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const invalidateSession = () => {
      setWorkspaces([]);
      setSession("closed");
      setLoading(false);
      setErrorCode(undefined);
    };
    const recordSessionProblem = (event: Event) => {
      const detail = (event as CustomEvent<{ code?: unknown }>).detail;
      if (typeof detail?.code === "string") setErrorCode(detail.code);
    };
    const checkSessionExpiry = () => {
      if (document.visibilityState === "visible") sessionCoordinator.checkExpiry();
    };
    window.addEventListener("sensoriq:session-invalidated", invalidateSession);
    window.addEventListener("sensoriq:session-problem", recordSessionProblem);
    document.addEventListener("visibilitychange", checkSessionExpiry);
    return () => {
      window.removeEventListener("sensoriq:session-invalidated", invalidateSession);
      window.removeEventListener("sensoriq:session-problem", recordSessionProblem);
      document.removeEventListener("visibilitychange", checkSessionExpiry);
    };
  }, []);

  useEffect(() => {
    if (session !== "ready") return;
    const controller = new AbortController();
    void api
      .GET("/api/v1/workspaces", { signal: controller.signal })
      .then(({ data, error }) => {
        if (controller.signal.aborted) return;
        if (error) {
          setErrorCode(problemCode(error) ?? "api.unavailable");
          setLoading(false);
          return;
        }
        if (data === undefined) {
          setErrorCode("api.unavailable");
          setLoading(false);
          return;
        }
        setWorkspaces(data);
        setLoading(false);
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setErrorCode("api.unavailable");
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [session, workspaceRetry]);

  const closeSession = async () => {
    try {
      const response = await fetch("/api/v1/local/session", {
        method: "DELETE",
        credentials: "same-origin",
      });
      if (!response.ok) throw new Error("session.logoutFailed");
      sessionCoordinator.invalidate();
    } catch {
      setErrorCode("session.logoutFailed");
    }
  };

  const errorTranslationKey = errorCode
    ? (PROBLEM_TRANSLATION_KEYS[errorCode] ?? "workspaces.loadFailed")
    : undefined;
  const errorMessage =
    session === "failed"
      ? t("session.bootstrapFailed")
      : session === "closed"
        ? t(errorTranslationKey ?? "session.closed")
        : errorTranslationKey
          ? t(errorTranslationKey)
          : undefined;
  const errorTitleKey =
    session === "failed"
      ? "session.bootstrapErrorTitle"
      : session === "closed" &&
          (errorCode === "auth.identity_invalid" || errorCode === "auth.identity_inactive")
        ? "session.identityErrorTitle"
        : session === "closed"
          ? "session.closedErrorTitle"
          : errorCode === "session.logoutFailed"
            ? "session.logoutErrorTitle"
            : "workspaces.errorTitle";

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        {t("navigation.skipToContent")}
      </a>
      <aside className="sidebar">
        <a className="brand" href="/" aria-label="SensorIQ">
          <span className="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 32 32" fill="none">
              <path d="M4 20h6l4-11 5 16 4-10h5" />
            </svg>
          </span>
          <span>SensorIQ</span>
        </a>

        <p className="nav-caption">{t("navigation.workspace")}</p>
        <nav aria-label={t("navigation.main")}>
          <a
            className="nav-item active"
            href="#workspaces"
            aria-current="page"
            title={t("navigation.workspaces")}
          >
            <span className="nav-symbol" aria-hidden="true">
              <svg viewBox="0 0 24 24" fill="none">
                <rect x="3" y="3" width="8" height="8" rx="1.5" />
                <rect x="13" y="3" width="8" height="8" rx="1.5" />
                <rect x="3" y="13" width="8" height="8" rx="1.5" />
                <rect x="13" y="13" width="8" height="8" rx="1.5" />
              </svg>
            </span>
            {t("navigation.workspaces")}
          </a>
        </nav>

        <div className="sidebar-footer">
          <span className="connection-dot" aria-hidden="true" />
          <span className="local-mode-label">{t("navigation.localMode")}</span>
        </div>
      </aside>

      <div className="main-panel">
        <header className="topbar">
          <p className="breadcrumb">
            <span>SensorIQ</span>
            <span aria-hidden="true">/</span>
            <strong>{t("navigation.workspaces")}</strong>
          </p>
          <div className="toolbar">
            <div className="language-switch" role="group" aria-label={t("settings.language")}>
              <button
                type="button"
                aria-label={t("settings.french")}
                aria-pressed={i18n.resolvedLanguage === "fr"}
                onClick={() => void i18n.changeLanguage("fr")}
              >
                FR
              </button>
              <button
                type="button"
                aria-label={t("settings.english")}
                aria-pressed={i18n.resolvedLanguage === "en"}
                onClick={() => void i18n.changeLanguage("en")}
              >
                EN
              </button>
            </div>
            {session === "ready" && (
              <button
                className="theme-button"
                type="button"
                aria-label={t("session.logout")}
                title={t("session.logout")}
                onClick={() => void closeSession()}
              >
                <svg viewBox="0 0 24 24" aria-hidden="true" fill="none">
                  <path d="M10 17l5-5-5-5" />
                  <path d="M15 12H3" />
                  <path d="M12 3h6a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-6" />
                </svg>
                {t("session.logout")}
              </button>
            )}
            <button
              className="theme-button"
              type="button"
              aria-label={t(theme === "light" ? "settings.darkMode" : "settings.lightMode")}
              title={t(theme === "light" ? "settings.darkMode" : "settings.lightMode")}
              onClick={() => setTheme((current) => (current === "light" ? "dark" : "light"))}
            >
              {theme === "light" ? (
                <svg viewBox="0 0 24 24" aria-hidden="true" fill="none">
                  <path d="M20.9 13A9 9 0 0 1 11 3.1 9 9 0 1 0 20.9 13Z" />
                </svg>
              ) : (
                <svg viewBox="0 0 24 24" aria-hidden="true" fill="none">
                  <circle cx="12" cy="12" r="4" />
                  <path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42" />
                </svg>
              )}
              {t(theme === "light" ? "settings.darkMode" : "settings.lightMode")}
            </button>
          </div>
        </header>

        <main id="main-content" tabIndex={-1}>
          <section className="page-heading" aria-labelledby="page-title">
            <p className="eyebrow">{t("workspace.eyebrow")}</p>
            <h1 id="page-title">{t("workspace.title")}</h1>
            <p className="page-description">{t("workspace.description")}</p>
          </section>

          <section className="workspace-section" id="workspaces" aria-labelledby="list-title">
            <div className="section-heading">
              <div>
                <h2 id="list-title">{t("workspace.listTitle")}</h2>
                <p>{t("workspace.listDescription")}</p>
              </div>
              {!loading && !errorMessage && (
                <span className="item-count">
                  {t("workspace.count", { count: workspaces.length })}
                </span>
              )}
            </div>

            {errorMessage && (
              <>
                <SessionNotice
                  title={t(errorTitleKey)}
                  message={errorMessage}
                />
                {session === "ready" && errorCode !== "session.logoutFailed" && (
                  <button
                    className="theme-button retry-button"
                    type="button"
                    onClick={() => {
                      setLoading(true);
                      setErrorCode(undefined);
                      setWorkspaceRetry((attempt) => attempt + 1);
                    }}
                  >
                    {t("workspaces.retry")}
                  </button>
                )}
              </>
            )}

            <div
              className="workspace-results"
              role="region"
              aria-label={t("workspace.listTitle")}
              aria-live="polite"
              aria-busy={loading}
            >
              {loading && (
                <p className="status-panel">
                  <span className="spinner" aria-hidden="true" />
                  {t("workspaces.loading")}
                </p>
              )}

              {!loading && !errorMessage && workspaces.length === 0 && (
              <div className="empty-panel">
                <span className="empty-icon" aria-hidden="true">
                  <svg viewBox="0 0 48 48" fill="none">
                    <path d="M7 15.5A3.5 3.5 0 0 1 10.5 12h9l4 4h14A3.5 3.5 0 0 1 41 19.5v17a3.5 3.5 0 0 1-3.5 3.5h-27A3.5 3.5 0 0 1 7 36.5v-21Z" />
                    <path d="M8 22h32" />
                  </svg>
                </span>
                <h3>{t("workspaces.emptyTitle")}</h3>
                <p>{t("workspaces.emptyDescription")}</p>
              </div>
            )}

            {!loading && !errorMessage && workspaces.length > 0 && (
              <ul className="workspace-list">
                {workspaces.map((workspace) => (
                  <li className="workspace-card" key={workspace.id}>
                    <span className="workspace-card-icon" aria-hidden="true">
                      <svg viewBox="0 0 24 24" fill="none">
                        <rect x="3" y="3" width="8" height="8" rx="1.5" />
                        <rect x="13" y="3" width="8" height="8" rx="1.5" />
                        <rect x="3" y="13" width="8" height="8" rx="1.5" />
                        <rect x="13" y="13" width="8" height="8" rx="1.5" />
                      </svg>
                    </span>
                    <div className="workspace-card-copy">
                      <h3>{workspace.name}</h3>
                      <p>{workspace.description || t("workspaces.noDescription")}</p>
                    </div>
                    <span className={`workspace-state state-${workspace.state}`}>
                      {t(`workspaces.state.${workspace.state}`)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            </div>
          </section>
        </main>
        <footer className="app-footer">
          <span>SensorIQ Next</span>
          <span>{t("footer.local")}</span>
        </footer>
      </div>
    </div>
  );
}

export default App;
