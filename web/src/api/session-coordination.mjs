export function createSessionCoordinator({
  channel,
  onInvalidate,
  now = Date.now,
  setTimer = setTimeout,
  clearTimer = clearTimeout,
}) {
  let sessionId;
  let idleExpiresAt;
  let absoluteExpiresAt;
  let timer;
  let invalidated = false;
  const retiredSessionIds = new Set();

  const cancelTimer = () => {
    if (timer !== undefined) clearTimer(timer);
    timer = undefined;
  };

  const scheduleExpiry = () => {
    cancelTimer();
    if (idleExpiresAt === undefined || absoluteExpiresAt === undefined) return;
    const expiresAt = Math.min(idleExpiresAt, absoluteExpiresAt);
    timer = setTimer(checkExpiry, Math.max(0, expiresAt - now()));
  };

  const invalidate = ({ broadcast = true } = {}) => {
    if (invalidated) return;
    const previousSessionId = sessionId;
    if (previousSessionId !== undefined) retiredSessionIds.add(previousSessionId);
    if (broadcast) {
      if (previousSessionId === undefined) {
        // Le cookie de session est partagé : un logout réussi ferme tous les onglets,
        // même si cet onglet n'a pas encore reçu sa première réponse authentifiée.
        channel?.postMessage({ type: "session-invalidated-all" });
      } else {
        channel?.postMessage({
          type: "session-invalidated",
          sessionId: previousSessionId,
        });
      }
    }
    sessionId = undefined;
    idleExpiresAt = undefined;
    absoluteExpiresAt = undefined;
    cancelTimer();
    invalidated = true;
    onInvalidate();
  };

  const checkExpiry = () => {
    if (
      idleExpiresAt !== undefined &&
      absoluteExpiresAt !== undefined &&
      now() >= Math.min(idleExpiresAt, absoluteExpiresAt)
    ) {
      invalidate();
    }
  };

  const receiveMessage = (event) => {
    const message = event.data;
    if (message?.type === "session-invalidated-all") {
      invalidate({ broadcast: false });
      return;
    }

    if (message?.type === "session-invalidated" && typeof message.sessionId === "string") {
      if (sessionId === undefined) {
        // L'onglet peut encore attendre sa première réponse authentifiée.
        // Le cookie étant partagé entre les onglets, cette invalidation concerne
        // aussi sa requête en vol : fermer ce document empêche son résultat tardif
        // de rétablir un état authentifié.
        retiredSessionIds.add(message.sessionId);
        invalidate({ broadcast: false });
        return;
      }
      if (message.sessionId === sessionId) invalidate({ broadcast: false });
      return;
    }

    if (message?.sessionId !== sessionId || typeof sessionId !== "string") return;

    if (
      message.type === "session-deadline" &&
      Number.isFinite(message.idleExpiresAt) &&
      Number.isFinite(message.absoluteExpiresAt)
    ) {
      idleExpiresAt = Math.max(idleExpiresAt ?? 0, message.idleExpiresAt);
      absoluteExpiresAt = Math.min(
        absoluteExpiresAt ?? Number.POSITIVE_INFINITY,
        message.absoluteExpiresAt,
      );
      scheduleExpiry();
    }
  };

  channel?.addEventListener("message", receiveMessage);

  return {
    observeResponse(response) {
      // Une invalidation est terminale pour ce document : une réponse déjà en vol
      // ne doit pas pouvoir rétablir l'identité de session, même si elle était inconnue.
      if (invalidated) return;

      const nextSessionId = response.headers.get("X-SensorIQ-Session-Id");
      const nextIdleExpiresAt = Number(
        response.headers.get("X-SensorIQ-Session-Idle-Expires-At"),
      );
      const nextAbsoluteExpiresAt = Number(
        response.headers.get("X-SensorIQ-Session-Absolute-Expires-At"),
      );
      if (
        !nextSessionId ||
        !Number.isFinite(nextIdleExpiresAt) ||
        !Number.isFinite(nextAbsoluteExpiresAt) ||
        nextIdleExpiresAt <= 0 ||
        nextAbsoluteExpiresAt <= 0
      ) {
        return;
      }
      if (retiredSessionIds.has(nextSessionId)) return;

      if (sessionId !== nextSessionId) {
        if (sessionId !== undefined) retiredSessionIds.add(sessionId);
        sessionId = nextSessionId;
        idleExpiresAt = nextIdleExpiresAt;
        absoluteExpiresAt = nextAbsoluteExpiresAt;
      } else {
        // Les réponses peuvent arriver dans le désordre : une échéance absolue
        // plus ancienne ne doit jamais repousser la date réellement connue.
        idleExpiresAt = Math.max(idleExpiresAt ?? 0, nextIdleExpiresAt);
        absoluteExpiresAt = Math.min(
          absoluteExpiresAt ?? Number.POSITIVE_INFINITY,
          nextAbsoluteExpiresAt,
        );
      }
      if (Math.min(idleExpiresAt, absoluteExpiresAt) <= now()) {
        invalidate();
        return;
      }
      invalidated = false;
      scheduleExpiry();
      channel?.postMessage({
        type: "session-deadline",
        sessionId,
        idleExpiresAt,
        absoluteExpiresAt,
      });
    },
    getSessionId() {
      return sessionId;
    },
    invalidateIfCurrent(expectedSessionId) {
      if (sessionId !== undefined && expectedSessionId !== sessionId) return false;
      invalidate();
      return true;
    },
    invalidate() {
      invalidate();
    },
    checkExpiry,
    dispose() {
      cancelTimer();
      channel?.removeEventListener("message", receiveMessage);
    },
  };
}
