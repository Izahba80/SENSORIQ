import assert from "node:assert/strict";
import { test } from "node:test";

import { assertLaunchTokenExchangeResponse, createLaunchTokenExchanger } from "./bootstrap-core.mjs";

test("shares an in-flight launch-token exchange across repeated calls", async () => {
  let hash = "#launch=one-time-token&source=local";
  let clearCount = 0;
  let exchangeCount = 0;
  let resolveRequest;

  const request = new Promise((resolve) => {
    resolveRequest = resolve;
  });
  const exchangeLaunchToken = createLaunchTokenExchanger({
    readHash: () => hash,
    clearHash: () => {
      hash = "";
      clearCount += 1;
    },
    exchange: async (token) => {
      exchangeCount += 1;
      assert.equal(token, "one-time-token");
      await request;
    },
  });

  const first = exchangeLaunchToken();
  const second = exchangeLaunchToken();

  assert.strictEqual(first, second);
  assert.equal(hash, "");
  assert.equal(clearCount, 1);
  await Promise.resolve();
  assert.equal(exchangeCount, 1);

  resolveRequest();
  await Promise.all([first, second]);
});

test("does not call the exchange when the launch token is absent", async () => {
  let clearCount = 0;
  let exchangeCount = 0;
  const exchangeLaunchToken = createLaunchTokenExchanger({
    readHash: () => "#section=workspaces",
    clearHash: () => {
      clearCount += 1;
    },
    exchange: async () => {
      exchangeCount += 1;
    },
  });

  await exchangeLaunchToken();

  assert.equal(clearCount, 0);
  assert.equal(exchangeCount, 0);
});

test("keeps a failed one-time exchange from issuing duplicate requests", async () => {
  let exchangeCount = 0;
  const failure = new Error("auth.launch_invalid");
  const exchangeLaunchToken = createLaunchTokenExchanger({
    readHash: () => "#launch=invalid-token",
    clearHash: () => undefined,
    exchange: async () => {
      exchangeCount += 1;
      throw failure;
    },
  });

  const first = exchangeLaunchToken();
  await assert.rejects(first, failure);
  const second = exchangeLaunchToken();

  assert.strictEqual(first, second);
  await assert.rejects(second, failure);
  assert.equal(exchangeCount, 1);
});


test("accepts only the documented 204 launch-token exchange response", () => {
  assert.doesNotThrow(() => assertLaunchTokenExchangeResponse({ status: 204 }));
  for (const status of [200, 201, 202, 400, 401, 500]) {
    assert.throws(
      () => assertLaunchTokenExchangeResponse({ status }),
      { message: "auth.launch_invalid" },
    );
  }
});
