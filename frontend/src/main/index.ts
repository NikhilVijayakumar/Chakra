// The Chakra shell: signs the user in, lists the installed apps they may open, and runs each in its own window
// with the Chakra bridge. Apps never touch the CLI directly; their appId is set here, per window.
import { app, BrowserWindow, dialog, ipcMain } from 'electron'
import { existsSync } from 'node:fs'
import { join } from 'node:path'
import { prepareAppHost, registerAppHost, registerChakra } from '../library/main'
import type { AppHost } from '../library/main'

const hostAppId = process.env.CHAKRA_HOST_APP_ID ?? 'APP001' // Chakra's own row in the sheet's App tab
const resources = app.isPackaged ? process.resourcesPath : process.env.CHAKRA_RESOURCES_DIR ?? process.cwd()
const appsDir = process.env.CHAKRA_APPS_DIR ?? join(resources, 'apps')
const bundledCli = process.env.CHAKRA_CLI ?? join(resources, 'Chakra-CLI', process.platform === 'win32' ? 'chakra.exe' : 'chakra')
const preload = join(__dirname, '../preload/index.js')

prepareAppHost()
const ref: { host?: AppHost } = {}
const chakra = registerChakra({
  appId: (sender) => ref.host?.appIdFor(sender) ?? hostAppId,
  allow: (op, sender) => op !== 'prefs.set' || !ref.host?.isApp(sender), // theme and language are changed in Chakra only
  defaultCliPath: existsSync(bundledCli) ? bundledCli : undefined,
  chooseFile: async () => {
    const options = { properties: ['openFile' as const], filters: process.platform === 'win32' ? [{ name: 'chakra', extensions: ['exe'] }] : [] }
    const r = win ? await dialog.showOpenDialog(win, options) : await dialog.showOpenDialog(options)
    return r.canceled ? null : r.filePaths[0] ?? null
  }
})
let win: BrowserWindow | null = null
ref.host = registerAppHost({ ipc: ipcMain, appsDir, hostAppId, cliPath: chakra.cliPath, preload, window: () => win })

app.whenReady().then(() => {
  win = new BrowserWindow({
    width: 1280,
    height: 800,
    title: 'Chakra',
    webPreferences: { preload, contextIsolation: true, sandbox: true }
  })
  if (process.env['ELECTRON_RENDERER_URL']) void win.loadURL(process.env['ELECTRON_RENDERER_URL'])
  else void win.loadFile(join(__dirname, '../renderer/index.html'))
})
app.on('window-all-closed', () => app.quit())
