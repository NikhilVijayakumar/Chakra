# Spec: karma-product-apps

## Requirements
- R1 The Karma variant lists only the product apps the signed-in person may use and opens each in a tab inside the Karma window; theme, language, sign-in and sync are the shell's.
- R2 A manifest may declare an app CLI; the host runs one persistent session for it per open tab, closes it with the tab, and exposes it to that app's page only (`window.chakra.app.call`).
- R3 The host sets the acting employee and app in the app CLI's environment; a page cannot override them.
- R4 An app with no code is shown as a placeholder tile ("coming soon") that can be granted access in advance and cannot start anything.
- R5 An app that is not granted to the person, or not installed, is not listed and cannot be opened.
- R6 Opening, closing and reopening an app tab leaves no orphan CLI process.

## Scenarios
- A person granted Vani and Naradasutra sees both tiles; Vani opens with its own backend running; Naradasutra shows "coming soon".
- Switching Karma to Malayalam changes the shell and Vani together.
- Closing Vani's tab ends its CLI process; reopening starts a new one.
- A person without a grant for KathaSutra does not see its tile.
