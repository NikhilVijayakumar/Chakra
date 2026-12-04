// Packs the Chakra shell. scripts/build.py sets the paths: CHAKRA_UI_OUT (output), CHAKRA_CLI_DIR (the CLI folder,
// shipped as resources/Chakra-CLI) and CHAKRA_APPS_DIR (installed apps, shipped as resources/apps).
const resources = []
if (process.env.CHAKRA_CLI_DIR) resources.push({ from: process.env.CHAKRA_CLI_DIR, to: 'Chakra-CLI', filter: ['**/*', '!config/.env'] })
if (process.env.CHAKRA_APPS_DIR) resources.push({ from: process.env.CHAKRA_APPS_DIR, to: 'apps' })

module.exports = {
  appId: 'com.bavans.chakra',
  productName: 'Chakra',
  directories: { output: process.env.CHAKRA_UI_OUT || 'dist-app' },
  files: ['out/**', 'package.json'],
  extraResources: resources,
  win: { target: [{ target: process.env.CHAKRA_UI_TARGET || 'nsis', arch: ['x64'] }] },
  nsis: { oneClick: false, perMachine: false, allowToChangeInstallationDirectory: true, include: process.env.CHAKRA_NSIS_INCLUDE || undefined },
  linux: { target: ['dir'], category: 'Office' },
  publish: null
}
