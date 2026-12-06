// e2e on a real dev build (dharma window): Samanvaya create + edit a workflow, then the launcher's External apps and Settings tabs.
//   CHAKRA_TEST_EMAIL=.. CHAKRA_TEST_PASSWORD=.. node e2e/samanvaya-settings.mjs <dev build folder>
// Embedded app views are not Playwright pages, so the window opens a debugging port and the test attaches to it.
// It creates a workflow named "ZZ e2e <time>" in the real studio data; remove it afterwards (the script prints its name).
import { _electron as electron, chromium } from '@playwright/test'
import { mkdirSync, mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import assert from 'node:assert'

const [dev] = process.argv.slice(2)
const { CHAKRA_TEST_EMAIL: email, CHAKRA_TEST_PASSWORD: password } = process.env
assert(dev && email && password, 'usage: CHAKRA_TEST_EMAIL=.. CHAKRA_TEST_PASSWORD=.. node e2e/samanvaya-settings.mjs <dev folder>')
const shots = process.env.CHAKRA_SHOTS || mkdtempSync(join(tmpdir(), 'chakra-shots-'))
mkdirSync(shots, { recursive: true })
const exe = process.platform === 'win32' ? 'chakra.exe' : 'chakra'
const port = 9333
const app = await electron.launch({
  args: ['.', '--no-sandbox', `--remote-debugging-port=${port}`, `--user-data-dir=${mkdtempSync(join(tmpdir(), 'chakra-ud-'))}`],
  env: { ...process.env, CHAKRA_CLI: join(dev, 'Chakra-CLI', exe), CHAKRA_ENV_FILE: join(dev, 'Chakra-CLI', 'config', '.env'), CHAKRA_APPS_DIR: join(dev, 'apps'), CHAKRA_VARIANT: 'dharma' }
})
const w = await app.firstWindow()
const t = 30_000
const log = (m) => console.log('•', m)
const name = 'ZZ e2e ' + new Date().toISOString().slice(11, 19)
let browser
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

  // ---- the launcher's other tabs
  await w.getByTestId('tab-helpers').click()
  await w.waitForTimeout(1500)
  await w.screenshot({ path: join(shots, '20-external-apps.png') })
  const ext = (await w.getByTestId('launcher').innerText()).replace(/\s+/g, ' ')
  log('External apps: ' + ext.slice(0, 300))
  assert(!/did not work|error|failed/i.test(ext), 'External apps tab shows an error')
  await w.getByTestId('tab-settings').click()
  await w.waitForTimeout(2000)
  await w.screenshot({ path: join(shots, '21-settings.png') })
  const set = (await w.getByTestId('launcher').innerText()).replace(/\s+/g, ' ')
  log('Settings: ' + set.slice(0, 400))
  assert(!/did not work|error|failed/i.test(set), 'Settings tab shows an error')
  await w.getByTestId('tab-apps').click()

  // ---- Samanvaya
  await w.getByTestId('launcher').getByText('Samanvaya', { exact: true }).first().click()
  await w.getByRole('tab', { name: /Samanvaya/ }).waitFor({ timeout: t })
  browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`)
  let page
  for (let i = 0; i < 60 && !page; i++) { page = browser.contexts().flatMap((c) => c.pages()).find((p) => p.url().startsWith('chakra-app://samanvaya')); if (!page) await w.waitForTimeout(500) }
  assert(page, 'Samanvaya page not found over the debugging port')
  page.on('console', (m) => { if (m.type() === 'error') log('samanvaya console error: ' + m.text()) })
  await page.getByRole('heading', { name: /How .* works/ }).waitFor({ timeout: t })
  await page.getByRole('button', { name: 'New workflow' }).first().click()
  await page.getByLabel('Name', { exact: true }).fill(name)
  await page.getByLabel('Description').fill('created by the e2e test')
  await page.getByLabel('First task').click()
  await page.getByRole('option').first().click()
  await page.screenshot({ path: join(shots, '22-new-workflow.png') })
  await page.getByRole('button', { name: 'Create', exact: true }).click()
  await page.getByText('Workflow created.').waitFor({ timeout: t })
  await page.getByRole('heading', { name }).waitFor({ timeout: t })
  log('created ' + name)
  await page.screenshot({ path: join(shots, '23-created.png') })

  // edit: rename, add a step, move it up, save
  await page.getByRole('button', { name: 'Edit', exact: true }).click()
  const renamed = name + ' v2'
  await page.getByLabel('Name', { exact: true }).fill(renamed)
  const before = await page.getByRole('button', { name: 'Remove' }).count()
  await page.getByRole('combobox').filter({ hasText: 'Add a step' }).click()
  await page.getByRole('option').first().click()
  await page.waitForTimeout(500)
  const after = await page.getByRole('button', { name: 'Remove' }).count()
  assert.equal(after, before + 1, 'adding a step adds a row')
  await page.getByRole('button', { name: 'Move up' }).last().click()
  await page.screenshot({ path: join(shots, '24-editing.png') })
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await page.getByText('Saved.').waitFor({ timeout: t })
  await page.getByRole('heading', { name: renamed }).waitFor({ timeout: t })
  const rows = await page.getByRole('row').count()
  log(`saved as ${renamed}; table rows ${rows}`)
  assert(rows >= 3, 'the workflow shows its two steps (plus the header row)')

  // it is really stored: reload the page (it stays on the workflow) and find the workflow again from the map
  await page.reload()
  await page.getByRole('heading', { name: renamed }).waitFor({ timeout: t })
  assert.equal(await page.getByRole('row').count(), rows, 'the steps survive a reload')
  await page.getByText('Map', { exact: true }).first().click()
  await page.getByRole('heading', { name: /How .* works/ }).waitFor({ timeout: t })
  await page.getByText(renamed).first().waitFor({ timeout: t })
  await page.screenshot({ path: join(shots, '25-after-reload.png') })
  log('PASS: ' + shots + '\nremove the test workflow named: ' + renamed)
} catch (e) {
  await w.screenshot({ path: join(shots, 'zz-failure.png') }).catch(() => {})
  console.error('FAIL:', e.message.split('\n').slice(0, 6).join('\n'), '\nscreenshots:', shots, '\ntest workflow name (remove it): ' + name)
  process.exitCode = 1
} finally {
  await browser?.close().catch(() => {})
  await app.close()
}
