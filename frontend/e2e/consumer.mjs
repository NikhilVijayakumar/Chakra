// e2e: node e2e/consumer.mjs <chakra-cli> <seeded CHAKRA_HOME>   (after `electron-vite build`; seed with backend/tests/seed_demo.py)
// Drives the shell: configure CLI, sign in, see only the app the user may open, open it, and check the embedded app
// runs with its own appId and reaches the CLI only through the bridge.
import { _electron as electron } from '@playwright/test'
import { copyFileSync, mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import assert from 'node:assert'

const [cli, home] = process.argv.slice(2)
const ud = mkdtempSync(join(tmpdir(), 'chakra-ud-'))
copyFileSync(join(home, 'c.sqlite'), join(home, 'chakra.sqlite'))

const appsDir = mkdtempSync(join(tmpdir(), 'chakra-apps-'))
for (const [id, name] of [['APP003', 'Rita'], ['APP004', 'Mula']]) {
  const d = join(appsDir, id)
  mkdirSync(d)
  writeFileSync(join(d, 'chakra-app.json'), JSON.stringify({ id, name, version: '1.0.0' }))
  writeFileSync(join(d, 'index.html'), `<!doctype html><body><div id="out">loading</div><script>
    (async () => {
      const s = await window.chakra.session()
      const r = await window.chakra.call('content.get', { appId: 'evil', content: 'departments' })
      const first = await window.chakra.prefs.get()
      document.title = 'theme:' + first.data.theme
      window.chakra.prefs.onChange((p) => { document.title = 'theme:' + p.theme + ' lang:' + p.language })
      window.__setPrefs = () => window.chakra.prefs.set({ theme: 'dark' })
      document.getElementById('out').textContent = 'APP ' + s.appId + ' user ' + (s.user && s.user.name) + ' rows ' + (r.ok ? r.data.rows.length : r.error.code) + ' node ' + typeof require
    })()
  </script></body>`)
}

const app = await electron.launch({
  args: ['.', '--no-sandbox', `--user-data-dir=${ud}`],
  env: { ...process.env, CHAKRA_HOME: home, CHAKRA_HOST_APP_ID: 'chakra-demo', CHAKRA_APPS_DIR: appsDir }
})
const w = await app.firstWindow()
const t = 20_000
await w.getByLabel('Path to the Chakra CLI executable').fill(cli)
await w.getByRole('button', { name: 'Verify' }).click()
await w.getByTestId('verify-result').waitFor({ timeout: t })
await w.getByRole('button', { name: 'Save' }).click()

await w.getByLabel('Email', { exact: true }).fill('asha@x.com')
await w.getByLabel('Password', { exact: true }).fill('secret')
await w.getByRole('button', { name: 'Sign in' }).click()
await w.getByTestId('launcher').waitFor({ timeout: t })
await w.getByText('Rita').waitFor({ timeout: t })
assert.equal(await w.getByText('Mula').count(), 0, 'an app the user may not open must not be listed')

await w.getByRole('button', { name: 'Open' }).click()
// The app opens as a tab (a view inside this window), not a window of its own.
await w.getByRole('tab', { name: /Rita/ }).waitFor({ timeout: t })
// Playwright lists only BrowserWindows, so reach the app views through the main process.
const appViews = () => app.evaluate(({ webContents }) => webContents.getAllWebContents().filter((c) => c.getURL().startsWith('chakra-app://')).map((c) => c.id))
const outOf = (id) => app.evaluate(({ webContents }, id) => webContents.fromId(id).executeJavaScript("document.getElementById('out').textContent"), id)
assert.equal((await app.windows()).length, 1, 'an app is a tab, not a window')
let ids = []
for (let i = 0; i < 100 && !ids.length; i++) { ids = await appViews(); if (!ids.length) await new Promise((r) => setTimeout(r, 200)) }
assert.equal(ids.length, 1)
let text = ''
for (let i = 0; i < 100 && !text.includes('APP APP003'); i++) { text = await outOf(ids[0]); if (!text.includes('APP APP003')) await new Promise((r) => setTimeout(r, 200)) }
assert.match(text, /user Asha/)
assert.match(text, /node undefined/, 'the embedded app must have no Node access')
assert.doesNotMatch(text, /rows app_not_enabled|rows not_/, 'content calls must work under the app id set by Chakra')

// Theme and language belong to Chakra: changing the theme in the shell reaches the open app, and the app cannot change it.
const title = () => app.evaluate(({ webContents }) => webContents.getAllWebContents().find((c) => c.getURL().startsWith('chakra-app://')).getTitle())
const until = async (f, want) => { for (let i = 0; i < 50; i++) { if ((await f()).includes(want)) return; await new Promise((r) => setTimeout(r, 200)) } assert.fail('timed out waiting for ' + want) }
await until(title, 'theme:light')
const refused = await app.evaluate(({ webContents }) => webContents.getAllWebContents().find((c) => c.getURL().startsWith('chakra-app://')).executeJavaScript('window.__setPrefs().then((r) => r.ok ? "ok" : r.error.code)'))
assert.equal(refused, 'forbidden', 'an app must not change the theme')
await w.getByRole('button', { name: 'Switch to dark theme' }).click()
await until(title, 'theme:dark')
await w.getByRole('button', { name: 'Switch to light theme' }).waitFor({ timeout: t })

// Language: the window's own texts change, and so does what the app is told.
await w.getByRole('combobox', { name: 'Language' }).click()
await w.getByRole('option', { name: 'हिन्दी' }).click()
await until(title, 'lang:hi')
await w.getByRole('tab', { name: 'ऐप्स' }).waitFor({ timeout: t })
await w.getByRole('combobox').click()
await w.getByRole('option', { name: 'English' }).click()
await until(title, 'lang:en')
await w.getByRole('tab', { name: 'Apps' }).waitFor({ timeout: t })

// Settings: the CLI location can be changed any time (Choose opens the system picker, so only its presence is checked).
await w.getByRole('button', { name: 'Settings' }).click()
await w.getByRole('button', { name: 'Choose file' }).waitFor({ timeout: t })
await w.getByRole('button', { name: 'Close' }).click()

// Back to the launcher tab keeps the app alive; opening it again does not add a second tab.
await w.getByRole('tab', { name: 'Apps' }).click()
await w.getByRole('button', { name: 'Open' }).click()
assert.equal(await w.getByRole('tab', { name: /Rita/ }).count(), 1, 'an open app is shown, not opened twice')
assert.equal((await appViews()).length, 1)

// Closing the tab destroys the app and returns to the launcher; the launcher tab itself cannot be closed.
await w.getByRole('button', { name: 'Close Rita' }).click()
await w.getByRole('tab', { name: /Rita/ }).waitFor({ state: 'detached', timeout: t })
await w.getByTestId('launcher').waitFor({ timeout: t })
await new Promise((r) => setTimeout(r, 500))
assert.equal((await appViews()).length, 0, 'closing the tab frees the app view')
assert.equal(await w.getByRole('button', { name: /^Close / }).count(), 0)
console.log('E2E OK:', text)
await app.close()
