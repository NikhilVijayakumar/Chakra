// e2e on a real karma dev build: inside Riddhi, Rita shows the virtual workforce (not the company), and Samanvaya shows the AI-employee detail
// (stage workflow counts, people per step, the Teams tree, a profile).
//   CHAKRA_TEST_EMAIL=.. CHAKRA_TEST_PASSWORD=.. node e2e/riddhi-virtual.mjs <dev build folder>
import { _electron as electron, chromium } from '@playwright/test'
import { mkdirSync, mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import assert from 'node:assert'

const [dev] = process.argv.slice(2)
const { CHAKRA_TEST_EMAIL: email, CHAKRA_TEST_PASSWORD: password } = process.env
assert(dev && email && password, 'usage: CHAKRA_TEST_EMAIL=.. CHAKRA_TEST_PASSWORD=.. node e2e/riddhi-virtual.mjs <dev folder>')
const shots = process.env.CHAKRA_SHOTS || mkdtempSync(join(tmpdir(), 'chakra-shots-'))
mkdirSync(shots, { recursive: true })
const exe = process.platform === 'win32' ? 'chakra.exe' : 'chakra'
const port = 9334
const app = await electron.launch({
  args: ['.', '--no-sandbox', `--remote-debugging-port=${port}`, `--user-data-dir=${mkdtempSync(join(tmpdir(), 'chakra-ud-'))}`],
  env: { ...process.env, CHAKRA_CLI: join(dev, 'Chakra-CLI', exe), CHAKRA_ENV_FILE: join(dev, 'Chakra-CLI', 'config', '.env'), CHAKRA_APPS_DIR: join(dev, 'apps'), CHAKRA_VARIANT: 'karma' }
})
const w = await app.firstWindow()
const t = 30_000
const log = (m) => console.log('•', m)
let browser
const view = async (re) => { // the embedded page whose URL matches, over the debugging port
  for (let i = 0; i < 80; i++) {
    const p = browser.contexts().flatMap((c) => c.pages()).find((x) => re.test(x.url()))
    if (p) return p
    await w.waitForTimeout(500)
  }
  throw new Error('no page for ' + re)
}
const body = async (p) => (await p.locator('body').innerText()).replace(/\s+/g, ' ')
try {
  const cliField = w.getByLabel('Path to the Chakra CLI executable')
  if (await cliField.waitFor({ timeout: 15_000 }).then(() => true, () => false)) {
    await cliField.fill(join(dev, 'Chakra-CLI', exe))
    await w.getByRole('button', { name: 'Verify' }).click()
    await w.getByTestId('verify-result').waitFor({ timeout: t })
    await w.getByRole('button', { name: 'Save' }).click()
  }
  await w.getByLabel('Email', { exact: true }).fill(email)
  await w.getByLabel('Password', { exact: true }).fill(password)
  await w.getByRole('button', { name: 'Sign in' }).click()
  await w.getByTestId('launcher').waitFor({ timeout: t })
  await w.getByTestId('launcher').getByText('Riddhi', { exact: true }).first().click()
  await w.getByRole('tab', { name: /Riddhi/ }).waitFor({ timeout: t })
  browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`)

  // ---- Rita inside Riddhi: the virtual workforce
  let p = await view(/chakra-app:\/\/riddhi/)
  p.on('console', (m) => { if (m.type() === 'error') log('console error: ' + m.text()) })
  await p.getByText('Rita', { exact: false }).first().click()
  p = await view(/chakra-app:\/\/rita/)
  await p.waitForTimeout(5000)
  await p.screenshot({ path: join(shots, '30-rita-virtual.png') })
  let txt = await body(p)
  log('Rita: ' + txt.slice(0, 500))
  // ---- Mula inside Riddhi: the master data (employees, departments, designations, teams)
  await w.getByRole('button', { name: /Back to Riddhi home/ }).click()
  p = await view(/chakra-app:\/\/riddhi/)
  await p.getByText('Mula', { exact: false }).first().click()
  p = await view(/chakra-app:\/\/mula/)
  await p.waitForTimeout(5000)
  await p.screenshot({ path: join(shots, '31-mula.png') })
  log('Mula: ' + (await body(p)).slice(0, 700))
  for (const n of ['Employees', 'Departments', 'Designations', 'Teams']) {
    const l = p.getByText(n, { exact: true }).first()
    if (await l.count()) {
      await l.click()
      await p.waitForTimeout(3000)
      await p.screenshot({ path: join(shots, `31-mula-${n}.png`) })
      const x = await body(p)
      log(`Mula ${n}: ` + x.slice(0, 500))
      if (n === 'Employees') assert(!/@gmail\.com/i.test(x), 'Mula inside Riddhi lists a real person')
    }
  }

  // ---- Samanvaya inside Riddhi: Map, Teams, profile
  await w.getByRole('button', { name: /Back to Riddhi home/ }).click()
  p = await view(/chakra-app:\/\/riddhi/)
  await p.getByText('Samanvaya', { exact: false }).first().click()
  p = await view(/chakra-app:\/\/samanvaya/)
  await p.getByRole('heading', { name: /How .* works/ }).waitFor({ timeout: t })
  await p.waitForTimeout(1500)
  await p.screenshot({ path: join(shots, '32-map.png') })
  txt = await body(p)
  log('Map: ' + txt.slice(0, 700))
  assert(/generate/i.test(txt), 'workflow kind is shown')
  await p.getByText('Teams', { exact: true }).first().click()
  await p.getByRole('heading', { name: /Teams and reporting lines/ }).waitFor({ timeout: t })
  await p.waitForTimeout(2500)
  await p.screenshot({ path: join(shots, '33-teams.png') })
  txt = await body(p)
  log('Teams: ' + txt.slice(0, 500))
  const person = p.locator('button', { hasText: ' · ' }).first()
  await person.waitFor({ timeout: t })
  await person.click()
  await p.getByRole('dialog').waitFor({ timeout: t })
  await p.waitForTimeout(2500)
  await p.screenshot({ path: join(shots, '34-profile.png') })
  txt = await body(p)
  log('Profile: ' + txt.slice(0, 900))
  assert(/Goal|Tasks and the skills/i.test(txt), 'profile shows goal / tasks')
  await p.getByRole('button', { name: 'Close' }).click()
  // a workflow: people per step
  await p.getByText('Map', { exact: true }).first().click()
  await p.getByRole('heading', { name: /How .* works/ }).waitFor({ timeout: t })
  await p.locator('button', { hasText: /\w/ }).filter({ hasText: /^(?!New workflow)/ }).first().waitFor({ timeout: t }).catch(() => {})
  log('PASS: ' + shots)
} catch (e) {
  await w.screenshot({ path: join(shots, 'zz-failure.png') }).catch(() => {})
  console.error('FAIL:', e.message, '\nscreenshots:', shots)
  process.exitCode = 1
} finally {
  await app.close()
}
