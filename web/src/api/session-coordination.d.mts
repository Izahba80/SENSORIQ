type SessionChannel = Pick<
  BroadcastChannel,
  "postMessage" | "addEventListener" | "removeEventListener"
>;

export function createSessionCoordinator(options: {
  channel?: SessionChannel;
  onInvalidate: () => void;
  now?: () => number;
  setTimer?: (callback: () => void, delay: number) => ReturnType<typeof setTimeout>;
  clearTimer?: (timer: ReturnType<typeof setTimeout>) => void;
}): {
  observeResponse(response: { headers: Pick<Headers, "get"> }): void;
  getSessionId(): string | undefined;
  invalidateIfCurrent(expectedSessionId: string | undefined): boolean;
  invalidate(): void;
  checkExpiry(): void;
  dispose(): void;
};
