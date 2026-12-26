/** Where a secret outlives a page load. A native build replaces it with the phone's keychain. */
export interface SecretStorage {
  read(key: string): string | null;
  write(key: string, value: string): void;
  remove(key: string): void;
  /** Whether nothing under a key means that nothing is there. */
  canRead(): boolean;
}

/** This tab only: closing it forgets everything. A browser that blocks storage remembers nothing. */
export const tabStorage: SecretStorage = {
  read: (key) => attempt(() => sessionStorage.getItem(key)) ?? null,
  write: (key, value) => void attempt(() => sessionStorage.setItem(key, value)),
  remove: (key) => void attempt(() => sessionStorage.removeItem(key)),
  canRead: () => attempt(() => sessionStorage.getItem('')) !== undefined,
};

function attempt<T>(use: () => T): T | undefined {
  try {
    return use();
  } catch {
    return undefined;
  }
}
