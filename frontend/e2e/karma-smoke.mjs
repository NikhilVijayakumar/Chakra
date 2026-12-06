// e2e against a real dev build: node e2e/karma-smoke.mjs <dev build folder, e.g. E:/BAVANS/Dev/Chakra> [variant]
// Needs CHAKRA_TEST_EMAIL and CHAKRA_TEST_PASSWORD in the environment (never in a file). Launches the variant like run-<variant>.cmd,
// signs in, and walks the launcher, a suite app (Riddhi) opening a member in the same tab, and Home. Screenshots go to CHAKRA_SHOTS (default: temp).
import { _electron as electron } from '@playwright/test'
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import assert from 'node:assert'

const [dev, variant = 'karma'] = process.argv.slice(2)
const { CHAKRA_TEST_EMAIL: email, CHAKRA_TEST_PASSWORD: password } = process.env
assert(dev && email && password, 'usage: CHAKRA_TEST_EMAIL=.. CHAKRA_TEST_PASSWORD=.. node e2e/karma-smoke.mjs <dev folder> [variant]')
const shots = process.env.CHAKRA_SHOTS || mkdtempSync(join(tmpdir(), 'chakra-shots-'))
mkdirSync(shots, { recursive: true })
const exe = process.platform === 'win32' ? 'chakra.exe' : 'chakra'
const app = await electron.launch({
  args: ['.', '--no-sandbox', `--user-data-dir=${mkdtempSync(join(tmpdir(), 'chakra-ud-'))}`],
  env: { ...process.env, CHAKRA_CLI: join(dev, 'Chakra-CLI', exe), CHAKRA_ENV_FILE: join(dev, 'Chakra-CLI', 'config', '.env'), CHAKRA_APPS_DIR: join(dev, 'apps'), CHAKRA_VARIANT: variant }
})
const w = await app.firstWindow()
const t = 30_000
const shot = (n) => w.screenshot({ path: join(shots, n + '.png') })
const shotView = async (id, n) => writeFileSync(join(shots, n + '.png'), Buffer.from(await app.evaluate(async ({ webContents }, id) => (await webContents.fromId(id).capturePage()).toPNG().toString('base64'), id), 'base64')) // the embedded view is not in the window's own screenshot
const clickIn = async (id, name) => { // click a button of an embedded page by its text, retrying while the page is still loading
  for (let i = 0; ; i++) {
    try { return await app.evaluate(({ webContents }, [id, name]) => webContents.fromId(id).executeJavaScript(`[...document.querySelectorAll('button,[role=button]')].find((b) => /${name}/i.test(b.textContent)).click()`), [id, name]) }
    catch (e) { if (i >= 8) throw e; await new Promise((r) => setTimeout(r, 700)) }
  }
}
const log = (m) => console.log('•', m)
const views = () => app.evaluate(({ webContents }) => webContents.getAllWebContents().filter((c) => c.getURL().startsWith('chakra-app://')).map((c) => ({ id: c.id, url: c.getURL() })))
w.on('console', (m) => { if (m.type() === 'error') console.log('window console error:', m.text()) })
try {
  const cliField = w.getByLabel('Path to the Chakra CLI executable')
  if (await cliField.waitFor({ timeout: 15_000 }).then(() => true, () => false)) { // a fresh profile: point the window at the CLI first
    await cliField.fill(join(dev, 'Chakra-CLI', exe))
    await w.getByRole('button', { name: 'Verify' }).click()
    await w.getByTestId('verify-result').waitFor({ timeout: t })
    await w.getByRole('button', { name: 'Save' }).click()
  }
  await w.getByLabel('Email', { exact: true }).waitFor({ timeout: 60_000 }).catch(async () => { await shot('00-start'); throw new Error('no sign-in screen; see ' + shots) })
  await shot('01-login')
  await w.getByLabel('Email', { exact: true }).fill(email)
  await w.getByLabel('Password', { exact: true }).fill(password)
  await w.getByRole('button', { name: 'Sign in' }).click()
  await w.getByTestId('launcher').waitFor({ timeout: t })
  await w.waitForTimeout(1500)
  await shot('02-launcher')
  const cards = await w.getByTestId('launcher').getByRole('heading').allInnerTexts().catch(() => [])
  log('launcher text: ' + (await w.getByTestId('launcher').innerText()).replace(/\s+/g, ' ').slice(0, 400))
  void cards
  const title = await w.title()
  log('window title: ' + title)
  if (variant !== 'karma') { // a variant without a suite: the internal tools are in the launcher and open as their own tabs
    for (const n of ['Rita', 'Mula', 'Arpana', 'Yojana', 'Kaala', 'Samanvaya']) await w.getByTestId('launcher').getByText(n, { exact: true }).first().waitFor({ timeout: t })
    assert.equal(await w.getByText('Riddhi', { exact: true }).count(), 0, 'Riddhi is Karma only')
    await w.getByTestId('launcher').getByText('Rita', { exact: true }).first().click()
    await w.getByRole('tab', { name: /Rita/ }).waitFor({ timeout: 10_000 })
    let ids = []
    for (let i = 0; i < 60 && !ids.length; i++) { ids = await views(); if (!ids.length) await w.waitForTimeout(300) }
    await w.waitForTimeout(3000)
    await shotView(ids[0].id, '10-dharma-rita-view')
    const rt = (await app.evaluate(({ webContents }, id) => webContents.fromId(id).executeJavaScript('document.body.innerText'), ids[0].id)).replace(/\s+/g, ' ')
    assert(/Welcome/i.test(rt), 'Rita did not load: ' + rt.slice(0, 160))
    log('PASS (' + variant + '): ' + shots)
    await app.close()
    process.exit(0)
  }
  assert.equal(await w.getByText('Mula', { exact: true }).count(), 0, 'Mula must be inside Riddhi, not in the launcher')
  await w.getByText('Riddhi', { exact: true }).first().waitFor({ timeout: t })
  await w.getByTestId('launcher').getByText('Riddhi', { exact: true }).first().click() // the whole card opens the app
  const opened = await w.getByRole('tab', { name: /Riddhi/ }).waitFor({ timeout: 10_000 }).then(() => true, () => false)
  assert(opened, 'Riddhi did not open as a tab')
  let vs = []
  for (let i = 0; i < 60 && !vs.length; i++) { vs = await views(); if (!vs.length) await w.waitForTimeout(300) }
  assert.equal(vs.length, 1, 'one app view')
  await w.waitForTimeout(2500)
  await shot('03-riddhi'); await shotView(vs[0].id, '03-riddhi-view')
  const text = () => app.evaluate(({ webContents }, id) => webContents.fromId(id).executeJavaScript('document.body.innerText'), vs[0].id)
  const t1 = (await text()).replace(/\s+/g, ' ')
  log('Riddhi page: ' + t1.slice(0, 300))
  for (const n of ['Mula', 'Arpana', 'Yojana', 'Samanvaya']) assert(t1.toLowerCase().includes(n.toLowerCase()), `Riddhi should list ${n}`)
  for (const n of ['Rita', 'Kaala']) assert(!t1.toLowerCase().includes(n.toLowerCase()), `${n} is attendance: not in Riddhi`)
  // open Mula inside the same tab
  await clickIn(vs[0].id, 'mula')
  await w.waitForTimeout(3500)
  const after = await views()
  log('views after opening Mula: ' + JSON.stringify(after))
  assert.equal(after.length, 1, 'still one view (no new tab)')
  assert.match(after[0].url, /chakra-app:\/\/mula\//, 'the same view now shows Mula')
  assert.equal(await w.getByRole('tab').count(), 2, 'tabs: Apps + Riddhi only')
  await shot('04-mula-inside-riddhi'); await shotView(after[0].id, '04-mula-view')
  const home = w.getByRole('button', { name: /Back to Riddhi home/ })
  await home.waitFor({ timeout: t })
  await home.click()
  await w.waitForTimeout(2500)
  const back = await views()
  assert.match(back[0].url, /chakra-app:\/\/riddhi\//, 'Home shows Riddhi again')
  assert.equal(await home.count(), 0, 'no Home button on the selector')
  await shot('05-home'); await shotView(back[0].id, '05-home-view')
  // Samanvaya inside Riddhi: the workflow map reads real studio data through the bridge
  await clickIn(back[0].id, 'samanvaya')
  await w.waitForTimeout(5000)
  const sv = await views()
  assert.match(sv[0].url, /chakra-app:\/\/samanvaya\//, 'Samanvaya opens in the same view')
  await shotView(sv[0].id, '06-samanvaya-view')
  const st = (await app.evaluate(({ webContents }, id) => webContents.fromId(id).executeJavaScript('document.body.innerText'), sv[0].id)).replace(/\s+/g, ' ')
  log('Samanvaya page: ' + st.slice(0, 400))
  assert(!/did not work|not_synced|forbidden|app_not_enabled/i.test(st), 'Samanvaya shows an error: ' + st.slice(0, 200))
  log('PASS: ' + shots)
} catch (e) {
  await shot('zz-failure').catch(() => {})
  console.error('FAIL:', e.message, '\nscreenshots:', shots)
  process.exitCode = 1
} finally {
  await app.close()
}
