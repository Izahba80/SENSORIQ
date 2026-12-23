import assert from "node:assert/strict";
import { test } from "node:test";

import { createSessionCoordinator } from "./session-coordination.mjs";

function createHarness() {
  let currentTime = 1_000;
  let nextTimerId = 0;
  const timers = new Map();
  const messages = [];
  const listeners = new Set();
  let invalidations = 0;
  const channel = {
    postMessage: (message) => messages.push(message),
    addEventListener: (_type, listener) => listeners.add(listener),
    removeEventListener: (_type, listener) => listeners.delete(listener),
    deliver: (data) => {
      for (const listener of listeners) listener({ data });
    },
  };
  const coordinator = createSessionCoordinator({
    channel,
    onInvalidate: () => {
      invalidations += 1;
    },
    now: () => currentTime,
    setTimer: (callback, delay) => {
      const id = ++nextTimerId;
      timers.set(id, { callback, at: currentTime + delay });
      return id;
    },
    clearTimer: (id) => timers.delete(id),
  });
  return {
    coordinator,
    channel,
    messages,
    timers,
    get invalidations() {
      return invalidations;
    },
    advance(milliseconds) {
      currentTime += milliseconds;
      for (const [id, timer] of [...timers]) {
        if (timer.at <= currentTime) {
          timers.delete(id);
          timer.callback();
        }
      }
    },
  };
}

function response(sessionId, idleExpiresAt = 61_000, absoluteExpiresAt = 601_000) {
  return {
    headers: new Headers({
      "X-SensorIQ-Session-Id": sessionId,
      "X-SensorIQ-Session-Idle-Expires-At": String(idleExpiresAt),
      "X-SensorIQ-Session-Absolute-Expires-At": String(absoluteExpiresAt),
    }),
  };
}

test("expires locally at the earliest server-provided session deadline", () => {
  const harness = createHarness();
  harness.coordinator.observeResponse(response("session-a", 21_000, 601_000));

  harness.advance(19_999);
  assert.equal(harness.invalidations, 0);

  harness.advance(1);
  assert.equal(harness.invalidations, 1);
  assert.equal(harness.messages.at(-1).type, "session-invalidated");
});

test("accepts refreshed deadlines from a later authenticated response", () => {
  const harness = createHarness();
  harness.coordinator.observeResponse(response("session-a", 21_000, 601_000));
  harness.advance(10_000);
  harness.coordinator.observeResponse(response("session-a", 41_000, 601_000));
  harness.advance(20_000);

  assert.equal(harness.invalidations, 0);
  harness.advance(10_000);
  assert.equal(harness.invalidations, 1);
});

test("an out-of-order response cannot extend a newer server-side idle deadline", () => {
  const harness = createHarness();
  const delayedResponse = response("session-a", 21_000, 601_000);

  harness.advance(9_000);
  harness.coordinator.observeResponse(response("session-a", 40_000, 601_000));
  harness.advance(15_000);
  harness.coordinator.observeResponse(delayedResponse);

  harness.advance(14_999);
  assert.equal(harness.invalidations, 0);
  harness.advance(1);
  assert.equal(harness.invalidations, 1);
});

test("a first authenticated response received after expiry is rejected immediately", () => {
  const harness = createHarness();
  const delayedResponse = response("session-a", 21_000, 601_000);

  harness.advance(25_000);
  harness.coordinator.observeResponse(delayedResponse);

  assert.equal(harness.invalidations, 1);
  assert.equal(harness.coordinator.getSessionId(), undefined);
  assert.equal(harness.messages.at(-1).type, "session-invalidated");
});

test("another tab's authenticated activity refreshes the idle deadline", () => {
  const harness = createHarness();
  harness.coordinator.observeResponse(response("session-a", 21_000, 601_000));
  harness.advance(10_000);
  harness.channel.deliver({
    type: "session-deadline",
    sessionId: "session-a",
    idleExpiresAt: 41_000,
    absoluteExpiresAt: 601_000,
  });
  harness.advance(20_000);

  assert.equal(harness.invalidations, 0);
  harness.advance(10_000);
  assert.equal(harness.invalidations, 1);
});

test("a deadline message cannot extend the absolute deadline", () => {
  const harness = createHarness();
  harness.coordinator.observeResponse(response("session-a", 61_000, 21_000));
  harness.channel.deliver({
    type: "session-deadline",
    sessionId: "session-a",
    idleExpiresAt: 100_000,
    absoluteExpiresAt: 100_000,
  });

  harness.advance(20_000);
  assert.equal(harness.invalidations, 1);
});

test("ignores stale cross-tab messages for another session", () => {
  const harness = createHarness();
  harness.coordinator.observeResponse(response("session-new"));

  harness.channel.deliver({ type: "session-invalidated", sessionId: "session-old" });
  harness.channel.deliver({
    type: "session-deadline",
    sessionId: "session-old",
    idleExpiresAt: 100_000,
    absoluteExpiresAt: 200_000,
  });

  assert.equal(harness.invalidations, 0);
});

test("matching cross-tab invalidation clears the session without rebroadcasting", () => {
  const harness = createHarness();
  harness.coordinator.observeResponse(response("session-a"));

  harness.channel.deliver({ type: "session-invalidated", sessionId: "session-a" });

  assert.equal(harness.invalidations, 1);
  assert.equal(harness.messages.filter((message) => message.type === "session-invalidated").length, 0);
  assert.equal(harness.timers.size, 0);
});

test("cross-tab invalidation closes a tab before its first authenticated response", () => {
  const harness = createHarness();

  harness.channel.deliver({ type: "session-invalidated", sessionId: "session-a" });
  harness.coordinator.observeResponse(response("session-a"));

  assert.equal(harness.coordinator.getSessionId(), undefined);
  assert.equal(harness.invalidations, 1);
  assert.equal(harness.timers.size, 0);
  assert.equal(harness.messages.length, 0);
});

test("broadcasts a global invalidation before the session identity is known", () => {
  const harness = createHarness();
  harness.coordinator.invalidate();

  assert.equal(harness.invalidations, 1);
  assert.deepEqual(harness.messages, [{ type: "session-invalidated-all" }]);
});

test("global cross-tab invalidation closes a tab before its first authenticated response", () => {
  const harness = createHarness();

  harness.channel.deliver({ type: "session-invalidated-all" });
  harness.coordinator.observeResponse(response("session-a"));

  assert.equal(harness.coordinator.getSessionId(), undefined);
  assert.equal(harness.invalidations, 1);
  assert.equal(harness.timers.size, 0);
  assert.equal(harness.messages.length, 0);
});

test("ignores malformed or missing server deadline headers", () => {
  const harness = createHarness();
  harness.coordinator.observeResponse({
    headers: new Headers({ "X-SensorIQ-Session-Id": "session-a" }),
  });

  assert.equal(harness.timers.size, 0);
  assert.equal(harness.invalidations, 0);
});

test("a stale 401 from an earlier session cannot invalidate the current session", () => {
  const harness = createHarness();
  harness.coordinator.observeResponse(response("session-old"));
  assert.equal(harness.coordinator.getSessionId(), "session-old");

  harness.coordinator.observeResponse(response("session-current"));
  const invalidated = harness.coordinator.invalidateIfCurrent("session-old");

  assert.equal(invalidated, false);
  assert.equal(harness.coordinator.getSessionId(), "session-current");
  assert.equal(harness.invalidations, 0);
});

test("a 401 for the current session invalidates it", () => {
  const harness = createHarness();
  harness.coordinator.observeResponse(response("session-current"));

  const invalidated = harness.coordinator.invalidateIfCurrent("session-current");

  assert.equal(invalidated, true);
  assert.equal(harness.coordinator.getSessionId(), undefined);
  assert.equal(harness.invalidations, 1);
});

test("native BroadcastChannel propagates invalidation between coordinators", async () => {
  const channelName = `sensoriq-session-test-${crypto.randomUUID()}`;
  const firstChannel = new BroadcastChannel(channelName);
  const secondChannel = new BroadcastChannel(channelName);
  let secondInvalidations = 0;
  const first = createSessionCoordinator({
    channel: firstChannel,
    onInvalidate: () => undefined,
  });
  const second = createSessionCoordinator({
    channel: secondChannel,
    onInvalidate: () => {
      secondInvalidations += 1;
    },
  });

  try {
    first.observeResponse(response("shared-session"));
    second.observeResponse(response("shared-session"));
    first.invalidate();

    await new Promise((resolve) => setTimeout(resolve, 30));
    assert.equal(secondInvalidations, 1);
    assert.equal(second.getSessionId(), undefined);
  } finally {
    first.dispose();
    second.dispose();
    firstChannel.close();
    secondChannel.close();
  }
});

test("native BroadcastChannel propagates logout when the initiating tab has no session identity", async () => {
  const channelName = `sensoriq-session-global-test-${crypto.randomUUID()}`;
  const firstChannel = new BroadcastChannel(channelName);
  const secondChannel = new BroadcastChannel(channelName);
  let secondInvalidations = 0;
  const first = createSessionCoordinator({
    channel: firstChannel,
    onInvalidate: () => undefined,
  });
  const second = createSessionCoordinator({
    channel: secondChannel,
    onInvalidate: () => {
      secondInvalidations += 1;
    },
  });

  try {
    second.observeResponse(response("shared-session"));
    first.invalidate();

    await new Promise((resolve) => setTimeout(resolve, 30));
    assert.equal(secondInvalidations, 1);
    assert.equal(second.getSessionId(), undefined);
  } finally {
    first.dispose();
    second.dispose();
    firstChannel.close();
    secondChannel.close();
  }
});

test("a late authenticated response cannot resurrect an invalidated session", () => {
  const harness = createHarness();
  harness.coordinator.observeResponse(response("session-a"));
  harness.coordinator.invalidate();
  const messageCountAfterInvalidation = harness.messages.length;

  harness.coordinator.observeResponse(response("session-a"));

  assert.equal(harness.coordinator.getSessionId(), undefined);
  assert.equal(harness.invalidations, 1);
  assert.equal(harness.messages.length, messageCountAfterInvalidation);
  assert.equal(harness.timers.size, 0);
});

test("a late response from a superseded session cannot replace the current session", () => {
  const harness = createHarness();
  harness.coordinator.observeResponse(response("session-old"));
  harness.coordinator.observeResponse(response("session-current"));

  harness.coordinator.observeResponse(response("session-old"));

  assert.equal(harness.coordinator.getSessionId(), "session-current");
  assert.equal(harness.invalidations, 0);
});

test("a late authenticated response cannot establish a session after invalidation before identity is known", () => {
  const harness = createHarness();
  harness.coordinator.invalidate();
  const messageCountAfterInvalidation = harness.messages.length;

  harness.coordinator.observeResponse(response("session-late"));

  assert.equal(harness.coordinator.getSessionId(), undefined);
  assert.equal(harness.invalidations, 1);
  assert.equal(harness.messages.length, messageCountAfterInvalidation);
  assert.equal(harness.timers.size, 0);
});
