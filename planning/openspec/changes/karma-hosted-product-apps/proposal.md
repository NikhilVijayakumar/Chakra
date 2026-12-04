# Change Proposal: karma-hosted-product-apps

## 1. Problem and motivation
Dharma lists the internal apps (Rita, Mula, Arpana, Yojana, Kaala) after sign-in and opens each inside the Chakra window, with one theme, one language, one sign-in and one sync. The product tools (Vani, KathaSutra, ChitraKathaSutra, Naradasutra) are separate Electron apps that each sign in and run on their own, so people have no single place to open them and nothing controls who may use which.

## 2. Desired outcome
A **Karma** variant of the same Chakra shell: sign in once, see only the product apps the person may use, open each in a tab inside Karma, with Karma's theme and language and the same sync, exactly like Dharma.

## 3. Scope
In scope:
- Karma variant: its own `apps.json`, name and host row; Naradasutra as a placeholder tile until it has code.
- Host: let a hosted app bring its own backend. A manifest may declare an app CLI; the host runs one persistent session per open app tab and exposes it to that app only.
- Host: for apps that also have Electron main-process logic, a defined way to run it (decided per app, see design).
- Apps, one at a time, in this order: Vani (no main-process logic of its own), KathaSutra (24 IPC handlers), ChitraKathaSutra (239 IPC handlers, `node-pty` terminal).

Out of scope: rewriting the apps' own features, moving their data into Google Sheets, a shared coding-agent terminal in the shell (a later change; agents call the Chakra CLI directly).

## 4. Success criteria
- Karma starts, signs in, lists only the granted product apps and opens them as tabs; theme, language and sync follow the shell.
- Vani runs inside Karma with its own CLI and no change to how it behaves standalone.
- Naradasutra appears as a "coming soon" tile and can be granted access in advance.
- Each later app is a separate, reviewed step with its own acceptance list.
