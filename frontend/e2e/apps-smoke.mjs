// Smoke: node e2e/apps-smoke.mjs <chakra-cli> <seeded CHAKRA_HOME> <builtAppDir> [route]
// Opens one built app in the shell (as the demo app the user may open) and prints what it rendered.
import { _electron as electron } from '@playwright/test'
import { cpSync, copyFileSync, mkdirSync, mkdtempSync, writeFileSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const [cli, home, built, route = ''] = process.argv.slice(2)
const ud = mkdtempSync(join(tmpdir(), 'chakra-ud-'))
copyFileSync(join(home, 'c.sqlite'), join(home, 'chakra.sqlite'))
const appsDir = mkdtempSync(join(tmpdir(), 'chakra-apps-'))
const dest = join(appsDir, 'APP003')
cpSync(built, dest, { recursive: true })
const m = JSON.parse(readFileSync(join(built, 'chakra-app.json'), 'utf8'))
writeFileSync(join(dest, 'chakra-app.json'), JSON.stringify({ ...m, id: 'APP003' }))

const app = await electron.launch({ args: ['.', '--no-sandbox', `--user-data-dir=${ud}`], env: { ...process.env, CHAKRA_HOME: home, CHAKRA_HOST_APP_ID: 'chakra-demo', CHAKRA_APPS_DIR: appsDir } })
const w = await app.firstWindow()
await w.getByLabel('Path to the Chakra CLI executable').fill(cli)
await w.getByRole('button', { name: 'Verify' }).click()
await w.getByTestId('verify-result').waitFor({ timeout: 20000 })
await w.getByRole('button', { name: 'Save' }).click()
await w.getByLabel('Email', { exact: true }).fill('asha@x.com')
await w.getByLabel('Password', { exact: true }).fill('secret')
await w.getByRole('button', { name: 'Sign in' }).click()
await w.getByTestId('launcher').waitFor({ timeout: 20000 })
await w.getByRole('button', { name: 'Open' }).click()
await new Promise((r) => setTimeout(r, 7000))
// PICK=<language name as shown, e.g. മലയാളം>: switch the language in the shell after the app opened; the app follows live.
if (process.env.PICK) {
  await w.getByRole('combobox', { name: 'Language' }).click()
  await w.getByRole('option', { name: process.env.PICK }).click()
  await new Promise((r) => setTimeout(r, 2500))
}
const run = (js) => app.evaluate(({ webContents }, js) => { const c = webContents.getAllWebContents().find((c) => c.getURL().startsWith('chakra-app://')); return c ? c.executeJavaScript(js) : 'NO VIEW' }, js)
if (route) { console.log('nav', await run(`location.hash = '${route}'; location.href`)); await new Promise((r) => setTimeout(r, 2500)); console.log('href', await run('location.href')) }
console.log((await run('document.body.innerText')).replace(/\n+/g, ' | ').slice(0, 900))
await app.close()
