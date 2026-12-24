/** Where a secret outlives a page load. A native build replaces it with the phone's keychain. */
export interface SecretStorage {
  read(key: string): string | null;
  write(key: string, value: string): void;
  remove(key: string): void;
}

/** This tab only: closing it forgets everything. A browser that blocks storage remembers nothing. */
export const tabStorage: SecretStorage = {
  read: (key) => attempt(() => sessionStorage.getItem(key)),
  write: (key, value) => void attempt(() => sessionStorage.setItem(key, value)),
  remove: (key) => void attempt(() => sessionStorage.removeItem(key)),
};

function attempt<T>(use: () => T): T | null {
  try {
    return use();
  } catch {
    return null;
  }
}
