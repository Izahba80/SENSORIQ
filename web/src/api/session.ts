import { createSessionCoordinator } from "./session-coordination.mjs";

const channel =
  typeof BroadcastChannel === "undefined"
    ? undefined
    : new BroadcastChannel("sensoriq-local-session");

export const sessionCoordinator = createSessionCoordinator({
  channel,
  onInvalidate: () => {
    window.dispatchEvent(new Event("sensoriq:session-invalidated"));
  },
});
