# ADR: karma-hosted-product-apps
- Decision 1: product apps open inside Karma as tabs, like Dharma (owner's decision), not as separate windows. Consequence: the host must carry what each app's main process did.
- Decision 2: one persistent CLI session per open app tab, declared in the manifest and reachable only by that app. Rationale: the same protocol and process model Chakra already uses; no new transport.
- Decision 3: order of work is Vani, KathaSutra, ChitraKathaSutra by main-process size (0, 24, 239 handlers); Naradasutra is a placeholder tile (owner's decision).
- Decision 4 (to confirm): Karma gets its own host row in the App sheet.
