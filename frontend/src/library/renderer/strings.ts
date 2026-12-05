import { pratiEn } from './strings.prati'
import { hi } from './strings.hi'
import { ml } from './strings.ml'

export const defaultStrings = {
  brandName: 'Chakra',
  tagline: 'Initializing secure workspace',
  bootTitle: 'Starting up',
  stageCli: 'Locating Chakra CLI',
  stageHealth: 'Checking CLI health',
  stageSync: 'Checking synced content',
  stageApp: 'Checking app access',
  cliConfigTitle: 'Chakra CLI',
  cliPathLabel: 'Path to the Chakra CLI executable',
  verify: 'Verify',
  save: 'Save',
  syncNow: 'Sync now',
  clearCache: 'Clear cache and resync',
  googleTitle: 'Google account for creating files',
  googleHelp: 'Sign in once so Chakra can create spreadsheets and folders (projects, attendance). Reading and editing never needs a sign-in.',
  googleConnected: 'Connected: {account}',
  googleConnectedNoName: 'Connected',
  googleNotConnected: 'Not connected',
  googleNoClient: 'The Google OAuth client file is not set (oauth_client_path in the CLI settings).',
  googleConnect: 'Connect Google account',
  googleDisconnect: 'Disconnect',
  googleWaiting: 'Finish signing in in the browser window…',
  clearCacheConfirm: 'Delete the local copy and reload everything from the sheet? Changes not yet synced will be lost.',
  syncing: 'Syncing…',
  retry: 'Retry',
  tryAgain: 'Try again',
  chooseFile: 'Choose file',
  settings: 'Settings',
  close: 'Close',
  cancel: 'Cancel',
  launcherTitle: 'Your apps',
  appsTab: 'Apps',
  helpersTab: 'External apps',
  helpersIntro: 'Programs that run outside Chakra, such as ComfyUI or an audio server. Add each once, then start it here; it stops when you quit.',
  helperStart: 'Start',
  helperStop: 'Stop',
  helperLog: 'Log',
  helperStopped: 'Stopped',
  helperStarting: 'Starting…',
  helperRunning: 'Running',
  helperExited: 'Exited',
  helperLogEmpty: 'Nothing logged yet.',
  helperAdd: 'Add app',
  helperEdit: 'Edit',
  helperRemove: 'Remove',
  helperName: 'Name',
  helperDescription: 'What it is for (optional)',
  helperProgram: 'Program or script',
  helperProgramHelp: 'The .exe, .bat or .cmd that starts it (full path).',
  helperFolder: 'Working folder (optional)',
  helperArgs: 'Arguments (optional)',
  helperUrl: 'Address to wait for (optional)',
  helperBrowse: 'Browse',
  helperSave: 'Save',
  helperCancel: 'Cancel',
  helperBuiltin: 'Set up for this machine',
  helperNone: 'No external apps yet. Add ComfyUI, audio.cpp or any program you start from a command line.',
  launcherEmpty: 'No apps are available to you yet. Ask your administrator for access.',
  open: 'Open',
  readMore: 'Read more',
  aboutApp: 'About {name}',
  noDescription: 'No description yet.',
  noOverview: 'No overview has been written for this app yet.',
  launcherTab: 'Apps',
  closeTab: 'Close {name}',
  tabs: 'Open apps',
  language: 'Language',
  lightTheme: 'Switch to light theme',
  darkTheme: 'Switch to dark theme',
  signOut: 'Sign out',
  profile: 'Profile',
  configureCli: 'Configure CLI',
  loginTitle: 'Sign in',
  noAccessTitle: 'No access',
  noAccessMessage: 'You do not have access to this app. Please contact your administrator.',
  email: 'Email',
  password: 'Password',
  signIn: 'Sign in',
  forgot: 'Forgot password?',
  back: 'Back',
  sendOtp: 'Send code',
  otp: 'Code',
  verifyOtp: 'Verify code',
  newPassword: 'New password',
  resetPassword: 'Reset password',
  confirmPassword: 'Confirm password',
  passwordMismatch: 'Passwords do not match.',
  showPassword: 'Show password',
  hidePassword: 'Hide password',
  resetDone: 'Password updated. You can sign in now.',
  locked: 'Too many failed attempts. Try again in {s} seconds.',
  invalidCredentials: 'Invalid email or password.',
  syncTitle: 'Google Sheets sync',
  synced: 'Synced',
  notSynced: 'Not synced',
  pendingUpdates: 'pending updates: {n}',
  cliVersion: 'Version {version} (API {api})',
  saved: 'Saved',
  connected: 'Connected',
  failed: 'Failed',
  cliChecking: 'CLI: checking',
  cliConnected: 'CLI: connected',
  cliConnectedVersion: 'CLI: connected v{version}',
  cliNeedsAttention: 'CLI: needs attention',
  cliNotConnected: 'CLI: not connected',
  statePending: 'pending',
  stateRunning: 'running',
  stateOk: 'done',
  stateError: 'failed',
  stateWarn: 'attention',
  detailNotConfigured: 'not configured',
  detailCannotConnect: 'cannot connect',
  detailNotSynced: 'not synced'
}
export type Strings = typeof defaultStrings

/** Everything one language provides: window texts, messages by error code, a fallback message and Prati's own texts. */
export interface LanguagePack {
  strings: Strings
  errors: Record<string, string>
  fallback: string
  prati: Record<string, string>
}

/** Error code -> message. Anything unknown falls back to the generic text, never the raw CLI message. */
export const errorMessages: Record<string, string> = {
  invalid_credentials: 'Invalid email or password.',
  unknown_email: 'No active account for this email.',
  otp_invalid: 'That code is not correct.',
  otp_expired: 'That code has expired. Request a new one.',
  reset_token_invalid: 'The reset session expired. Start again.',
  email_unavailable: 'The email service is unavailable.',
  sheets_unavailable: 'Google Sheets is unavailable.',
  config_missing: 'The CLI is not fully configured.',
  not_synced: 'Content has not been synced yet.',
  app_not_enabled: 'This app is not enabled for your organization.',
  feature_denied: 'This app may not use that feature.',
  signin_required: 'Connect a Google account in Settings first; new spreadsheets are created in it.',
  project_forbidden: 'You are not allowed to do that in this project.',
  project_inactive: 'This project is inactive; reopen it to change it.',
  task_taken: 'Someone else already has that task.',
  last_product_owner: 'A project needs at least one product owner.',
  role_in_use: 'That role is still given to a member or a task.',
  sprint_conflict: 'That sprint change is not possible right now.',
  cli_unavailable: 'The CLI cannot be started. Check its location.',
  cli_timeout: 'The CLI did not respond in time.',
  cli_incompatible: 'This CLI version is not compatible.',
  invalid_request: 'Please check the values and try again.',
  validation_failed: 'Some values are not valid.',
  not_found: 'That item no longer exists.',
  content_read_only: 'That content cannot be changed.',
  quarantine_unknown: 'That quarantine entry no longer exists.',
  forbidden: 'This window cannot do that.',
  too_many_tabs: 'Close a tab first: only a limited number of apps can be open at once.',
  app_access_denied: 'You do not have access to this app.'
}
const en: LanguagePack = { strings: defaultStrings, errors: errorMessages, fallback: 'Something went wrong. Please try again.', prati: pratiEn }
// A language is one file (strings.<code>.ts) added here, plus its entry in LANGUAGES (shared/contract.ts).
const packs: Record<string, LanguagePack> = { en, hi, ml }

let active = 'en'
/** The language non-React code (error messages in hooks) speaks. Set by PrefsProvider when the preference changes. */
export const setActiveLanguage = (code: string): void => {
  active = code in packs ? code : 'en'
}
const packFor = (code: string): LanguagePack => packs[code] ?? en
export const stringsFor = (code: string): Strings => packFor(code).strings
export const pratiFor = (code: string): Record<string, string> => ({ ...en.prati, ...packFor(code).prati })
export const messageFor = (code: string, language: string = active): string => packFor(language).errors[code] ?? en.errors[code] ?? packFor(language).fallback
