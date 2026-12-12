export function createSessionCoordinator({
  channel,
  onInvalidate,
  now = Date.now,
  setTimer = setTimeout,
  clearTimer = clearTimeout,
}) {
  let sessionId;
  let expiresAt;
  let timer;
  let invalidated = false;

  const cancelTimer = () => {
    if (timer !== undefined) clearTimer(timer);
    timer = undefined;
  };

  const invalidate = ({ broadcast = true } = {}) => {
    if (invalidated) return;
    const previousSessionId = sessionId;
    if (broadcast && previousSessionId !== undefined) {
      channel?.postMessage({
        type: "session-invalidated",
        sessionId: previousSessionId,
      });
    }
    sessionId = undefined;
    expiresAt = undefined;
    cancelTimer();
    invalidated = true;
    onInvalidate();
  };

  const checkExpiry = () => {
    if (expiresAt !== undefined && now() >= expiresAt) invalidate();
  };

  const receiveMessage = (event) => {
    const message = event.data;
    if (
      message?.type === "session-invalidated" &&
      typeof message.sessionId === "string" &&
      message.sessionId === sessionId
    ) {
      invalidate({ broadcast: false });
    }
  };

  channel?.addEventListener("message", receiveMessage);

  return {
    observeResponse(response) {
      const nextSessionId = response.headers.get("X-SensorIQ-Session-Id");
      const idleSeconds = Number(response.headers.get("X-SensorIQ-Session-Idle-Expires-In"));
      const absoluteSeconds = Number(
        response.headers.get("X-SensorIQ-Session-Absolute-Expires-In"),
      );
      if (
        !nextSessionId ||
        !Number.isFinite(idleSeconds) ||
        !Number.isFinite(absoluteSeconds) ||
        idleSeconds <= 0 ||
        absoluteSeconds <= 0
      ) {
        return;
      }

      sessionId = nextSessionId;
      expiresAt = now() + Math.min(idleSeconds, absoluteSeconds) * 1000;
      invalidated = false;
      cancelTimer();
      timer = setTimer(checkExpiry, Math.max(0, expiresAt - now()));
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
