/// <reference types="vite/client" />

type Env<T> = Promise<{ ok: true; data: T } | { ok: false; error: { code: string; message: string } }>
interface SuiteApp { id: string; name: string; description: string; icon: string | null }

/** Provided by Chakra's preload for an embedded app. `suite` exists in a suite app's own page only. */
interface Window {
  chakra?: {
    prefs: {
      get(): Env<{ theme: 'light' | 'dark'; language: string }>
      onChange(cb: (p: { theme: 'light' | 'dark'; language: string }) => void): () => void
    }
    suite: { members(): Env<SuiteApp[]>; open(appId: string): Env<{ opened: true }> }
  }
}
