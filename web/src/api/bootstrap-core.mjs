export function createLaunchTokenExchanger({ readHash, clearHash, exchange }) {
  let exchangePromise;

  return function exchangeLaunchToken() {
    if (exchangePromise !== undefined) return exchangePromise;

    const token = new URLSearchParams(readHash().slice(1)).get("launch");
    if (token === null) return Promise.resolve();

    clearHash();
    exchangePromise = Promise.resolve().then(() => exchange(token));
    return exchangePromise;
  };
}


export function assertLaunchTokenExchangeResponse(response) {
  if (response?.status !== 204) throw new Error("auth.launch_invalid");
}
