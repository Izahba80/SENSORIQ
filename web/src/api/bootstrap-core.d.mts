export interface LaunchTokenExchangeDependencies {
  readHash: () => string;
  clearHash: () => void;
  exchange: (token: string) => Promise<void>;
}

export declare function createLaunchTokenExchanger(
  dependencies: LaunchTokenExchangeDependencies,
): () => Promise<void>;
