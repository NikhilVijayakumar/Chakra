// Contract between Chakra UI and the `chakra` CLI. Mirrors planning/.../api-contract.md.
export const SUPPORTED_API_VERSION = 4

export interface Ok<T> {
  ok: true
  data: T
  apiVersion?: number
}
export interface Fail {
  ok: false
  error: { code: string; message: string }
  apiVersion?: number
}
export type Envelope<T> = Ok<T> | Fail

export interface DoctorCheck {
  id: string
  ok: boolean
  message: string
}
export interface User {
  id: string
  email: string
  name: string
  role: string | null
}
export interface ContentSync {
  id: string
  synced: boolean
  rowCount: number
  lastSyncAt: number | null
  error: string | null
  /** Local edits not yet pushed to the sheet. */
  dirty: number
}
export interface SyncStatus {
  synced: boolean
  lastSyncAt: number | null
  contents: ContentSync[]
  /** Local edits not yet pushed. */
  pending: number
  /** Pending quarantine entries. */
  quarantined: number
}
export interface SyncResult {
  results: { target: string; rows: number; ok: boolean; pushed: number; message?: string }[]
  pushed: number
  pendingLeft: number
  quarantined: number
}
/** One attendance cell: an attendance key for an employee on a day. */
export interface AttendanceCell {
  employeeId: string
  year: number
  month: number
  day: number
  key: string
}
/** Is the year's attendance spreadsheet set, reachable and complete? */
export interface AttendanceStatus {
  year: number
  configured: boolean
  spreadsheetId: string | null
  reachable: boolean
  /** Month tabs (Jan..Dec) the spreadsheet does not have yet. */
  missing: string[]
  dirty: number
  error?: string
}
export interface AttendanceInitResult {
  year: number
  created: string[]
  spreadsheetId: string
  createdSheet: boolean
}
export interface AttendanceSyncResult {
  year: number
  pushed: number
  months: number
  errors: { month: number; message: string }[]
  pendingLeft: number
}
/** A content row: column name to text. Hidden columns (such as password hashes) are never present. */
export type Row = Record<string, string>
export type QuarantineReason = 'missing_id' | 'missing_required' | 'invalid_relation' | 'type_mismatch' | 'conflict'
export interface QuarantineEntry {
  id: string
  content: string
  recordId: string | null
  reason: QuarantineReason
  details: string
  sheetsData: Row
  localData: Row | null
  status: 'pending' | 'resolved' | 'rejected'
  createdAt: number
}
export interface AppInfo {
  appId: string
  enabled: boolean
  features: string[]
}
/** An installed app the signed-in user may open. */
export interface LaunchableApp {
  id: string
  name: string
  version: string
  /** One or two sentences, from the app's about/about.json ('' when it has none). */
  description: string
  /** The in-depth write-up, markdown, from the app's about folder ('' when it has none). */
  overview: string
  /** The app's icon as a data URL, or null (the launcher then shows its initial). */
  icon: string | null
}
/** Who an embedded app runs for: its id from the synced sheet ('' in the host window) and the signed-in user (null in the host window). */
export interface AppSession {
  appId: string
  user: User | null
}
export interface CliConfig {
  cliPath: string | null
  version: string | null
  verifiedAt: number | null
}
export interface VerifyResult {
  version: string
  apiVersion: number
  checks: DoctorCheck[]
  healthy: boolean
}

/** Operations the renderer may request. `appId` is injected by main, never by the renderer. */
export const OPS = {
  'auth.mode': ['auth', 'mode'],
  'auth.local': ['auth', 'local'],
  'auth.login': ['auth', 'login'],
  'auth.validateEmail': ['auth', 'validate-email'],
  'auth.otpSend': ['auth', 'otp-send'],
  'auth.otpVerify': ['auth', 'otp-verify'],
  'auth.resetPassword': ['auth', 'reset-password'],
  'sync.run': ['sync', 'run'],
  'sync.status': ['sync', 'status'],
  'sync.clear': ['sync', 'clear'],
  'app.info': ['app', 'info'],
  'app.can': ['app', 'can'],
  'content.get': ['content', 'get'],
  'content.create': ['content', 'create'],
  'content.update': ['content', 'update'],
  'content.delete': ['content', 'delete'],
  'quarantine.list': ['quarantine', 'list'],
  'quarantine.count': ['quarantine', 'count'],
  'quarantine.reject': ['quarantine', 'reject'],
  'quarantine.acceptSheets': ['quarantine', 'accept-sheets'],
  'quarantine.applyLocal': ['quarantine', 'apply-local'],
  'quarantine.fix': ['quarantine', 'fix'],
  'quarantine.deleteRecord': ['quarantine', 'delete-record'],
  'quarantine.scan': ['quarantine', 'scan'],
  'attendance.status': ['attendance', 'status'],
  'attendance.get': ['attendance', 'get'],
  'attendance.set': ['attendance', 'set'],
  'attendance.sync': ['attendance', 'sync'],
  'attendance.initYear': ['attendance', 'init-year'],
  'google.status': ['google', 'status'],
  'google.signin': ['google', 'signin'],
  'google.signout': ['google', 'signout'],
  'project.list': ['project', 'list'],
  'project.create': ['project', 'create'],
  'project.prepare': ['project', 'prepare'],
  'project.update': ['project', 'update'],
  'project.sync': ['project', 'sync'],
  'project.members': ['project', 'members'],
  'project.setMember': ['project', 'set-member'],
  'project.setRemote': ['project', 'set-remote'],
  'project.removeMember': ['project', 'remove-member'],
  'project.propose': ['project', 'propose'],
  'project.approve': ['project', 'approve'],
  'project.reject': ['project', 'reject'],
  'project.ensureOperational': ['project', 'ensure-operational'],
  'role.list': ['role', 'list'],
  'role.add': ['role', 'add'],
  'role.rename': ['role', 'rename'],
  'role.setActions': ['role', 'set-actions'],
  'role.remove': ['role', 'remove'],
  'project.planList': ['project', 'plan-list'],
  'project.milestoneSave': ['project', 'milestone-save'],
  'project.itemSave': ['project', 'item-save'],
  'project.epicSave': ['project', 'epic-save'],
  'sprint.list': ['sprint', 'list'],
  'sprint.create': ['sprint', 'create'],
  'sprint.update': ['sprint', 'update'],
  'sprint.start': ['sprint', 'start'],
  'sprint.close': ['sprint', 'close'],
  'task.list': ['task', 'list'],
  'task.add': ['task', 'add'],
  'task.update': ['task', 'update'],
  'task.plan': ['task', 'plan'],
  'task.unplan': ['task', 'unplan'],
  'task.complete': ['task', 'complete'],
  'task.claim': ['task', 'claim'],
  'task.release': ['task', 'release'],
  'time.log': ['time', 'log'],
  'time.list': ['time', 'list'],
  'time.delete': ['time', 'delete'],
  'report.timesheet': ['report', 'timesheet'],
  'report.sprint': ['report', 'sprint'],
  'studio.status': ['studio', 'status'],
  'studio.sync': ['studio', 'sync'],
  'studio.divisionList': ['studio', 'division-list'],
  'studio.divisionShow': ['studio', 'division-show'],
  'studio.employeeGet': ['studio', 'employee-get'],
  'studio.employeeUpdate': ['studio', 'employee-update'],
  'studio.projectList': ['studio', 'project-list'],
  'studio.taskList': ['studio', 'task-list'],
  'studio.worklogList': ['studio', 'worklog-list'],
  'studio.taskRun': ['studio', 'task-run'],
  'studio.plotAudit': ['studio', 'plot-audit'],
  'studio.auditStatus': ['studio', 'audit-status'],
  'studio.taskBrief': ['studio', 'task-brief'],
  'studio.portraitStatus': ['studio', 'portrait-status'],
  'studio.portraitPrompts': ['studio', 'portrait-prompts'],
  'studio.portraitGet': ['studio', 'portrait-get'],
  'studio.portraitGenerate': ['studio', 'portrait-generate'],
  'studio.workflowList': ['studio', 'workflow-list'],
  'studio.projectStart': ['studio', 'project-start'],
  'studio.reviewPoints': ['studio', 'review-points'],
  'studio.partAdd': ['studio', 'part-add'],
  'studio.storyHandover': ['studio', 'story-handover'],
  'studio.storyList': ['studio', 'story-list'],
  'studio.storyProject': ['studio', 'story-project'],
  'studio.storyShow': ['studio', 'story-show'],
  'studio.worklogReport': ['studio', 'worklog-report'],
  'studio.docGet': ['studio', 'doc-get'],
  'studio.docsExport': ['studio', 'docs-export'],
  'studio.memoryGet': ['studio', 'memory-get'],
  'studio.memoryAdd': ['studio', 'memory-add'],
  'studio.workflowShow': ['studio', 'workflow-show'],
  'studio.profileGet': ['studio', 'profile-get'],
  'studio.employeeHire': ['studio', 'employee-hire'],
  'studio.appOwner': ['studio', 'app-owner'],
  'studio.workflowGet': ['studio', 'workflow-get'],
  'studio.stageWorkflows': ['studio', 'stage-workflows'],
  'studio.graphQuery': ['studio', 'graph-query'],
  'studio.stageList': ['studio', 'stage-list'],
  'studio.templateList': ['studio', 'template-list'],
  'studio.templateAdd': ['studio', 'template-add'],
  'studio.templateUpdate': ['studio', 'template-update'],
  'studio.appTeamCreate': ['studio', 'app-team-create'],
  'studio.planningTeam': ['studio', 'planning-team'],
  'studio.tasktemplateList': ['studio', 'tasktemplate-list'],
  'studio.tasktemplateAdd': ['studio', 'tasktemplate-add'],
  'studio.tasktemplateUpdate': ['studio', 'tasktemplate-update'],
  'studio.artifactRead': ['studio', 'artifact-read'],
  'studio.artifactSave': ['studio', 'artifact-save'],
  'studio.artifactHistory': ['studio', 'artifact-history'],
  'studio.auditStamp': ['studio', 'audit-stamp'],
  'studio.auditTrail': ['studio', 'audit-trail'],
  'studio.auditPrune': ['studio', 'audit-prune'],
  'studio.reportAudit': ['studio', 'report-audit'],
  'studio.artifactList': ['studio', 'artifact-list'],
  'studio.harnessModels': ['studio', 'harness-models'],
  'studio.chat': ['studio', 'chat'],
  'studio.chatList': ['studio', 'chat-list'],
  'studio.proposalSend': ['studio', 'proposal-send'],
  'studio.proposalList': ['studio', 'proposal-list'],
  'studio.taskUpdate': ['studio', 'task-update'],
  'dhi.intake': ['dhi', 'intake'],
  'studio.promptNotes': ['studio', 'prompt-notes'],
  'studio.benchmarkPlot': ['studio', 'benchmark-plot'],
  'studio.benchmarkJudge': ['studio', 'benchmark-judge'],
  'studio.benchmarkImprove': ['studio', 'benchmark-improve'],
  'studio.benchmarkLeaderboard': ['studio', 'benchmark-leaderboard'],
  'studio.planStatus': ['studio', 'plan-status'],
  'studio.planSettings': ['studio', 'plan-settings'],
  'studio.planTemplate': ['studio', 'plan-template'],
  'studio.planStart': ['studio', 'plan-start'],
  'studio.planRun': ['studio', 'plan-run'],
  'studio.planApprove': ['studio', 'plan-approve'],
  'studio.workflowPlanning': ['studio', 'workflow-planning'],
  'studio.brainstormStart': ['studio', 'brainstorm-start'],
  'studio.brainstormShow': ['studio', 'brainstorm-show'],
  'studio.brainstormList': ['studio', 'brainstorm-list'],
  'studio.brainstormFeedback': ['studio', 'brainstorm-feedback'],
  'studio.brainstormDecide': ['studio', 'brainstorm-decide'],
  'studio.workflowRun': ['studio', 'workflow-run'],
  'studio.workflowStartStatus': ['studio', 'workflow-start-status'],
  'studio.repoWork': ['studio', 'repo-work'],
  'studio.consultUp': ['studio', 'consult-up'],
  'studio.messageList': ['studio', 'message-list'],
  'studio.messageSend': ['studio', 'message-send'],
  'studio.feedbackCorrect': ['studio', 'feedback-correct'],
  'studio.sprintLimits': ['studio', 'sprint-limits'],
  'studio.sprintEstimate': ['studio', 'sprint-estimate'],
  'studio.sprintRun': ['studio', 'sprint-run'],
  'studio.runJobStart': ['studio', 'run-job-start'],
  'studio.runJobStatus': ['studio', 'run-job-status'],
  'studio.runJobStop': ['studio', 'run-job-stop'],
  'studio.projectDelete': ['studio', 'project-delete'],
  'studio.projectUpdate': ['studio', 'project-update'],
  'studio.commandList': ['studio', 'command-list'],
  'studio.commandDecide': ['studio', 'command-decide'],
  'studio.commandRevoke': ['studio', 'command-revoke'],
  'studio.plotStoreAnalytics': ['studio', 'plot-store-analytics'],
  'studio.plotStoreCompare': ['studio', 'plot-store-compare'],
  'studio.harnessDefaults': ['studio', 'harness-defaults'],
  'studio.plotStoreGraph': ['studio', 'plot-store-graph'],
  'studio.plotStoreNodes': ['studio', 'plot-store-nodes'],
  'studio.plotStoreRefresh': ['studio', 'plot-store-refresh'],
  'studio.plotStoreErrors': ['studio', 'plot-store-errors'],
  'studio.plot2Settings': ['studio', 'plot2-settings'],
  'studio.plot2Overview': ['studio', 'plot2-overview'],
  'studio.plot2Build': ['studio', 'plot2-build'],
  'studio.plot2Accept': ['studio', 'plot2-accept'],
  'studio.plot2Graph': ['studio', 'plot2-graph'],
  'studio.plot2Checks': ['studio', 'plot2-checks'],
  'studio.plot2Chronology': ['studio', 'plot2-chronology'],
  'studio.plot2Timeline': ['studio', 'plot2-timeline'],
  'studio.plot2Where': ['studio', 'plot2-where'],
  'studio.plot2Places': ['studio', 'plot2-places'],
  'studio.plot2Calendar': ['studio', 'plot2-calendar'],
  'studio.plot2Trace': ['studio', 'plot2-trace'],
  'studio.plot2Sources': ['studio', 'plot2-sources'],
  'studio.plot2Domain': ['studio', 'plot2-domain'],
  'studio.plot2Domains': ['studio', 'plot2-domains'],
  'studio.plot2Intent': ['studio', 'plot2-intent'],
  'studio.plot2Analyse': ['studio', 'plot2-analyse'],
  'studio.plot2Findings': ['studio', 'plot2-findings'],
  'studio.plot2Weakness': ['studio', 'plot2-weakness'],
  'studio.plot2Analyzers': ['studio', 'plot2-analyzers'],
  'studio.plot2Issues': ['studio', 'plot2-issues'],
  'studio.plot2IssueUpdate': ['studio', 'plot2-issue-update'],
  'studio.plot2IssueMerge': ['studio', 'plot2-issue-merge'],
  'studio.plot2Gate': ['studio', 'plot2-gate'],
  'studio.plot2Counters': ['studio', 'plot2-counters'],
  'studio.plot2Drift': ['studio', 'plot2-drift'],
  'studio.plot2Passage': ['studio', 'plot2-passage'],
  'studio.plot2PatchPreview': ['studio', 'plot2-patch-preview'],
  'studio.plot2Lookups': ['studio', 'plot2-lookups'],
  'studio.plot2SprintCost': ['studio', 'plot2-sprint-cost'],
  'studio.plot2MigrateDryRun': ['studio', 'plot2-migrate-dry-run'],
  'studio.plot2Migrate': ['studio', 'plot2-migrate'],
  'studio.plot2Patch': ['studio', 'plot2-patch'],
  'studio.plot2Rename': ['studio', 'plot2-rename'],
  'studio.plotTemplateList': ['studio', 'plot-template-list'],
  'studio.plotTemplateGet': ['studio', 'plot-template-get'],
  'studio.plotTemplateSave': ['studio', 'plot-template-save'],
  'studio.plotTemplateImport': ['studio', 'plot-template-import'],
  'studio.plotTemplateExport': ['studio', 'plot-template-export'],
  'studio.plotTemplateValidate': ['studio', 'plot-template-validate'],
  'studio.plotTemplatePin': ['studio', 'plot-template-pin'],
  'studio.plotTplList': ['studio', 'plot-tpl-list'],
  'studio.plotTplGet': ['studio', 'plot-tpl-get'],
  'studio.plotTplCheck': ['studio', 'plot-tpl-check'],
  'studio.plotTplSave': ['studio', 'plot-tpl-save'],
  'studio.plotTplReset': ['studio', 'plot-tpl-reset'],
  'studio.plotTplDeprecate': ['studio', 'plot-tpl-deprecate'],
  'studio.plotEventList': ['studio', 'plot-event-list'],
  'studio.plotLibrary': ['studio', 'plot-library'],
  'studio.plotLibraryDoc': ['studio', 'plot-library-doc'],
  'studio.plotLibraryGraph': ['studio', 'plot-library-graph'],
  'studio.plotLibraryCheck': ['studio', 'plot-library-check'],
  'studio.plotKnowledgeStatus': ['studio', 'plot-knowledge-status'],
  'studio.plotKnowledgeBuild': ['studio', 'plot-knowledge-build'],
  'studio.plotKnowledgeRefresh': ['studio', 'plot-knowledge-refresh'],
  'studio.plotKnowledgeRefreshLog': ['studio', 'plot-knowledge-refresh-log'],
  'studio.plotKnowledgeLink': ['studio', 'plot-knowledge-link'],
  'studio.sprintReport': ['studio', 'sprint-report'],
  'studio.benchmarks': ['studio', 'benchmarks'],
  'studio.runList': ['studio', 'run-list'],
  'studio.runGet': ['studio', 'run-get'],
  'studio.feedbackAdd': ['studio', 'feedback-add'],
  'studio.feedbackList': ['studio', 'feedback-list'],
  'studio.feedbackUpdate': ['studio', 'feedback-update'],
  'studio.signoffList': ['studio', 'signoff-list'],
  'studio.signoffRecord': ['studio', 'signoff-record'],
  'studio.studioMap': ['studio', 'studio-map'],
  'studio.benchmarkBoard': ['studio', 'benchmark-board'],
  'studio.workflowAdd': ['studio', 'workflow-add'],
  'studio.workflowUpdate': ['studio', 'workflow-update'],
  'studio.stageAdd': ['studio', 'stage-add'],
  'studio.stageUpdate': ['studio', 'stage-update'],
  'studio.employeeList': ['studio', 'employee-list'],
  'dhi.schema': ['dhi', 'schema'],
  'dhi.companies': ['dhi', 'companies'],
  'dhi.groupSave': ['dhi', 'group-save'],
  'dhi.companySave': ['dhi', 'company-save'],
  'dhi.companyDelete': ['dhi', 'company-delete'],
  'dhi.export': ['dhi', 'export'],
  'dhi.import': ['dhi', 'import'],
  'dhi.dashboard': ['dhi', 'dashboard'],
  'dhi.forecast': ['dhi', 'forecast'],
  'dhi.finance': ['dhi', 'finance'],
  'dhi.hr': ['dhi', 'hr'],
  'dhi.hr-gaps': ['dhi', 'hr-gaps'],
  'dhi.onboard': ['dhi', 'onboard'],
  'dhi.auditList': ['dhi', 'audit-list'],
  'dhi.sheetsPush': ['dhi', 'sheets-push'],
  'dhi.recordList': ['dhi', 'record-list'],
  'dhi.recordSave': ['dhi', 'record-save'],
  'dhi.recordDelete': ['dhi', 'record-delete'],
  'dhi.externalReport': ['dhi', 'external-report'],
  'dhi.propose': ['dhi', 'propose'],
  'dhi.recommendationList': ['dhi', 'recommendation-list'],
  'dhi.decide': ['dhi', 'decide'],
  'dhi.outcome': ['dhi', 'outcome'],
  'dhi.delegate': ['dhi', 'delegate'],
  'dhi.advise': ['dhi', 'advise'],
  'dhi.review': ['dhi', 'review'],
  'dhi.settingsSave': ['dhi', 'settings-save'],
  'dhi.telegramStatus': ['dhi', 'telegram-status'],
  'dhi.telegramLink': ['dhi', 'telegram-link'],
  'dhi.telegramUnlink': ['dhi', 'telegram-unlink'],
  'dhi.send': ['dhi', 'send'],
  'dhi.mailPrefer': ['dhi', 'mail-prefer'],
  'dhi.messageList': ['dhi', 'message-list'],
  'dhi.tick': ['dhi', 'tick'],
  'dhi.board': ['dhi', 'board'],
  'dhi.publishing': ['dhi', 'publishing'],
  'dhi.publishingHide': ['dhi', 'publishing-hide'],
  'dhi.divisionProject': ['dhi', 'division-project'],
  'orders.list': ['orders', 'list'],
  'orders.control': ['orders', 'control'],
  'orders.review': ['orders', 'review'],
  'orders.read': ['orders', 'read'],
  'knowledge.open': ['knowledge', 'open'],
  'knowledge.gaps': ['knowledge', 'gaps'],
  'knowledge.gapDiscuss': ['knowledge', 'gap-discuss'],
  'knowledge.gapDraft': ['knowledge', 'gap-draft'],
  'knowledge.gapSave': ['knowledge', 'gap-save'],
  'knowledge.gapBook': ['knowledge', 'gap-book'],
  'knowledge.noteSave': ['knowledge', 'note-save'],
  'knowledge.storeDeclare': ['knowledge', 'store-declare'],
  'knowledge.people': ['knowledge', 'people'],
  'knowledge.storeDefine': ['knowledge', 'store-define'],
  'knowledge.storeList': ['knowledge', 'store-list'],
  'knowledge.storeSave': ['knowledge', 'store-save'],
  'knowledge.override': ['knowledge', 'override'],
  'knowledge.dataSave': ['knowledge', 'data-save'],
  'knowledge.analyse': ['knowledge', 'analyse'],
  'knowledge.audit': ['knowledge', 'audit'],
  'knowledge.flowChoose': ['knowledge', 'flow-choose'],
  'knowledge.templateList': ['knowledge', 'template-list'],
  'knowledge.templateSave': ['knowledge', 'template-save'],
  'knowledge.templateRetire': ['knowledge', 'template-retire'],
  'knowledge.flowOptions': ['knowledge', 'flow-options'],
  'knowledge.flowSetup': ['knowledge', 'flow-setup'],
  'knowledge.start': ['knowledge', 'start'],
  'knowledge.flowRun': ['knowledge', 'flow-run'],
  'knowledge.health': ['knowledge', 'health'],
  'knowledge.doc': ['knowledge', 'doc'],
  'knowledge.fileList': ['knowledge', 'file-list'],
  'knowledge.fileSave': ['knowledge', 'file-save'],
  'knowledge.fileEdit': ['knowledge', 'file-edit'],
  'knowledge.fileMove': ['knowledge', 'file-move'],
  'knowledge.fileShare': ['knowledge', 'file-share'],
  'knowledge.handover': ['knowledge', 'handover'],
  'knowledge.update': ['knowledge', 'update'],
  'knowledge.graphBuild': ['knowledge', 'graph-build'],
  'product.list': ['product', 'list'],
  'product.get': ['product', 'get'],
  'product.save': ['product', 'save'],
  'product.delete': ['product', 'delete'],
  'product.reportList': ['product', 'report-list'],
  'product.reportSave': ['product', 'report-save'],
  'release.list': ['release', 'list'],
  'release.get': ['release', 'get'],
  'release.save': ['release', 'save'],
  'release.delete': ['release', 'delete'],
  'knowledge.layers': ['knowledge', 'layers'],
  'knowledge.legacyPreview': ['knowledge', 'legacy-preview'],
  'knowledge.graphMigrate': ['knowledge', 'graph-migrate'],
  'knowledge.graphSave': ['knowledge', 'graph-save'],
  'knowledge.graphDelete': ['knowledge', 'graph-delete'],
  'knowledge.graphGet': ['knowledge', 'graph-get'],
  'knowledge.graphTree': ['knowledge', 'graph-tree'],
  'knowledge.graphSearch': ['knowledge', 'graph-search'],
  'knowledge.graphMap': ['knowledge', 'graph-map'],
  'knowledge.graphAnalyse': ['knowledge', 'graph-analyse'],
  'knowledge.graphAudit': ['knowledge', 'graph-audit'],
  'knowledge.graphAuditStatus': ['knowledge', 'graph-audit-status'],
  'knowledge.graphAuditStart': ['knowledge', 'graph-audit-start'],
  'knowledge.graphVersions': ['knowledge', 'graph-versions'],
  'knowledge.jobStart': ['knowledge', 'job-start'], // the three jobs are carried out in the main process (main/knowledgeJobs.ts), never by the CLI
  'knowledge.jobStatus': ['knowledge', 'job-status'],
  'knowledge.jobStop': ['knowledge', 'job-stop'],
  'knowledge.checkPlan': ['knowledge', 'check-plan'],
  'knowledge.menuPlan': ['knowledge', 'menu-plan'],
  'knowledge.fileDelete': ['knowledge', 'file-delete'],
  'knowledge.peopleData': ['knowledge', 'people-data'],
  'knowledge.projectStore': ['knowledge', 'project-store'],
  'knowledge.flowList': ['knowledge', 'flow-list'],
  'knowledge.chat': ['knowledge', 'chat'],
  'knowledge.chatList': ['knowledge', 'chat-list'],
  'service.notifications': ['service', 'notifications'],
  'service.work': ['service', 'work'],
  'dhi.knowledgeStatus': ['dhi', 'knowledge-status'],
  'dhi.knowledgeCheck': ['dhi', 'knowledge-check'],
  'dhi.knowledgeWeekly': ['dhi', 'knowledge-weekly'],
  'dhi.teamWork': ['dhi', 'team-work'],
  'dhi.meetingHold': ['dhi', 'meeting-hold'],
  'dhi.cycleAdvance': ['dhi', 'cycle-advance'],
  'dhi.gates': ['dhi', 'gates'],
  'dhi.gateSave': ['dhi', 'gate-save'],
  'dhi.knowledgeSubjects': ['dhi', 'knowledge-subjects'],
  'dhi.knowledgeSubject': ['dhi', 'knowledge-subject'],
  'dhi.sheetSave': ['dhi', 'sheet-save'],
  'dhi.sheetFill': ['dhi', 'sheet-fill'],
  'dhi.productMap': ['dhi', 'product-map'],
  'dhi.productReport': ['dhi', 'product-report'],
  'dhi.planDraft': ['dhi', 'plan-draft'],
  'dhi.planThread': ['dhi', 'plan-thread'],
  'dhi.planDiscuss': ['dhi', 'plan-discuss'],
  'dhi.planCompare': ['dhi', 'plan-compare'],
  'dhi.reviewList': ['dhi', 'review-list'],
  'dhi.reviewDecide': ['dhi', 'review-decide'],
  'handover.create': ['handover', 'create'],
  'handover.link': ['handover', 'link'],
  'handover.complete': ['handover', 'complete'],
  'handover.decline': ['handover', 'decline'],
  'handover.chains': ['handover', 'chains'],
  'handover.graph': ['handover', 'graph'],
  'review.start': ['review', 'start'],
  'review.heartbeat': ['review', 'heartbeat'],
  'review.pause': ['review', 'pause'],
  'review.comment': ['review', 'comment'],
  'review.finish': ['review', 'finish'],
  'project.proposals': ['project', 'proposals'],
  'change.propose': ['change', 'propose'],
  'change.approve': ['change', 'approve'],
  'graph.groups': ['graph', 'groups'],
  'graph.rebuild': ['graph', 'rebuild'],
  'graph.show': ['graph', 'show'],
  'graph.query': ['graph', 'query'],
  'graph.analyze': ['graph', 'analyze'],
  'graph.metrics': ['graph', 'metrics'],
  'workflow.difficulty': ['workflow', 'difficulty'],
  'workflow.audit': ['workflow', 'audit'],
  'workflow.propose': ['workflow', 'propose'],
  'workflow.approve': ['workflow', 'approve'],
  'template.fromRun': ['template', 'from-run'],
  'workflow.suggest': ['workflow', 'suggest'],
  'workflow.proposeFixes': ['workflow', 'propose-fixes'],
  'template.fill': ['template', 'fill'],
  'template.options': ['template', 'options'],
  'template.skeleton': ['template', 'skeleton'],
  'template.check': ['template', 'check'],
  'handover.projects': ['handover', 'projects'],
  'handover.chain': ['handover', 'chain'],
  'policy.list': ['policy', 'list'],
  'policy.save': ['policy', 'save'],
  'policy.delete': ['policy', 'delete'],
  'insight.divisions': ['insight', 'divisions'],
  'insight.decisionSave': ['insight', 'decision-save'],
  'insight.decisionList': ['insight', 'decision-list'],
  'insight.readiness': ['insight', 'readiness'],
  'insight.sourceProjects': ['insight', 'source-projects'],
  'insight.sourceRead': ['insight', 'source-read'],
  'insight.researchStart': ['insight', 'research-start'],
  'insight.researchList': ['insight', 'research-list'],
  'insight.researchShare': ['insight', 'research-share'],
  'insight.ceo': ['insight', 'ceo'],
  'sources.search': ['sources', 'search'],
  'sources.fetch': ['sources', 'fetch'],
  'sources.collect': ['sources', 'collect'],
  'sources.add': ['sources', 'add'],
  'sources.list': ['sources', 'list'],
  'sources.read': ['sources', 'read'],
  'sources.check': ['sources', 'check'],
  'sources.map': ['sources', 'map'],
  'sources.mapStatus': ['sources', 'map-status'],
  'sources.notes': ['sources', 'notes'],
  'flow.targets': ['flow', 'targets'],
  'flow.list': ['flow', 'list'],
  'flow.save': ['flow', 'save'],
  'flow.delete': ['flow', 'delete'],
  'dhi.team': ['dhi', 'team'],
  'dhi.colleagues': ['dhi', 'colleagues'],
  'dhi.chatPeople': ['dhi', 'chat-people'],
  'dhi.chatMessages': ['dhi', 'chat-messages'],
  'dhi.chatSend': ['dhi', 'chat-send'],
  'dhi.chatDecide': ['dhi', 'chat-decide'],
  'dhi.talk': ['dhi', 'talk'],
  'dhi.talkList': ['dhi', 'talk-list'],
  'dhi.feedbackGive': ['dhi', 'feedback-give'],
  'dhi.retrospective': ['dhi', 'retrospective'],
  'dhi.improvementList': ['dhi', 'improvement-list'],
  'dhi.improvementDecide': ['dhi', 'improvement-decide'],
  'prefs.get': ['prefs', 'get'],
  'prefs.set': ['prefs', 'set']
} as const
export type Op = keyof typeof OPS
/** Operations about a project's work: main adds the signed-in employee as `actorId`, so a renderer cannot act as someone else. */
export const ACTOR_PREFIXES = ['project.', 'role.', 'sprint.', 'task.', 'time.', 'report.', 'studio.', 'dhi.', 'flow.', 'insight.', 'handover.', 'policy.', 'review.', 'workflow.', 'template.', 'graph.', 'change.', 'knowledge.', 'orders.']
export const ACTOR_SCOPED: ReadonlySet<Op> = new Set<Op>((Object.keys(OPS) as Op[]).filter((o) => ACTOR_PREFIXES.some((p) => o.startsWith(p))))
export const APP_SCOPED: ReadonlySet<Op> = new Set<Op>(
  (Object.keys(OPS) as Op[]).filter((o) => o === 'auth.login' || o === 'auth.local' || o.startsWith('content.') || o.startsWith('quarantine.') || o.startsWith('app.') || o.startsWith('attendance.') || ACTOR_SCOPED.has(o))
)
/** Operations only the Chakra window may run (never an embedded app). */
export const SHELL_ONLY: ReadonlySet<Op> = new Set<Op>(['prefs.set', 'sync.clear', 'google.signin', 'google.signout', 'auth.local', 'service.work'])
export const LONG_OPS: ReadonlySet<Op> = new Set<Op>(['sync.run', 'quarantine.scan', 'attendance.sync', 'attendance.initYear', 'project.create', 'project.setRemote', 'project.prepare', 'project.sync', 'google.signin', 'studio.sync', 'studio.projectStart', 'studio.plotAudit', 'studio.harnessModels', 'knowledge.analyse', 'knowledge.audit', 'knowledge.graphAudit', 'knowledge.flowRun', 'dhi.advise', 'dhi.review', 'dhi.talk', 'dhi.sheetsPush', 'dhi.tick', 'insight.researchStart', 'sources.search', 'sources.fetch', 'sources.collect', 'sources.map', 'studio.reportAudit', 'studio.plotKnowledgeBuild', 'studio.plotStoreRefresh'])

export interface ChakraApi {
  cli: {
    get(): Promise<CliConfig>
    verify(path: string): Promise<Envelope<VerifyResult>>
    save(path: string): Promise<Envelope<VerifyResult>>
    /** Open the system file picker; the chosen path, or null when cancelled. */
    choose(): Promise<string | null>
    /** Verify the saved CLI: is it reachable, compatible and healthy right now? */
    status(): Promise<Envelope<VerifyResult>>
  }
  call<T = unknown>(op: Op, payload?: Record<string, unknown>): Promise<Envelope<T>>
  /**
   * An app that ships its own CLI (`cli` in its chakra-app.json): one command on that CLI's persistent session, which the host
   * starts for this tab and closes with it. The host sets who is acting and the data folders; the page cannot. An app with no CLI gets `no_app_cli`.
   */
  app: {
    call<T = unknown>(group: string, command: string, payload?: Record<string, unknown>): Promise<Envelope<T>>
    /** An app that ships its own main module (`main` in its chakra-app.json): one channel of that module, run by the host in a separate process. */
    invoke<T = unknown>(channel: string, ...args: unknown[]): Promise<Envelope<T>>
    /** An event the app's main module pushed to this page. Returns the unsubscribe function. */
    onEvent(channel: string, cb: (data: unknown) => void): () => void
    /** What this page shows now (the project open on screen), so the host does not raise a notification about what the owner is looking at. */
    setContext(context: { projectId?: string; page?: string; notify?: boolean } | null): void
  }
  /** The launcher: apps this user may open, and opening one in a tab (an app already open is just shown). */
  apps: {
    list(userId: string): Promise<Envelope<LaunchableApp[]>>
    open(appId: string, user: User): Promise<Envelope<{ opened: true }>>
  }
  /** The tab strip of the Chakra window. The launcher is always the first tab and cannot be closed. Shell only. */
  tabs: {
    state(): Promise<TabsState>
    /** Show an app's tab, or the launcher with `null`. */
    activate(appId: string | null): Promise<Envelope<TabsState>>
    /** Close an app's tab and free its memory; shows the tab to its left, or the launcher. */
    close(appId: string): Promise<Envelope<TabsState>>
    closeAll(): Promise<Envelope<TabsState>>
    /** A suite tab showing one of its apps goes back to the suite's own home page (the app selector), in the same tab. */
    home(appId: string): Promise<Envelope<TabsState>>
    /** Called after every change (open, close, switch). Returns the unsubscribe function. */
    onChange(cb: (state: TabsState) => void): () => void
  }
  /**
   * For a suite app (`suite` in its chakra-app.json, e.g. Riddhi): the member apps this user may open, and opening one in the suite's own tab
   * (no new tab). From then on the page is that member and calls are made as it; the tab strip's Home button comes back to the suite.
   */
  suite: {
    members(): Promise<Envelope<LaunchableApp[]>>
    open(appId: string): Promise<Envelope<{ opened: true }>>
  }
  /** Helper programs of the variant: list, start, stop and the last log lines. Chakra window only. */
  helpers: {
    list(): Promise<Envelope<HelperInfo[]>>
    start(id: string): Promise<Envelope<HelperInfo[]>>
    stop(id: string): Promise<Envelope<HelperInfo[]>>
    log(id: string): Promise<Envelope<string[]>>
    /** Add (no id) or change one of the owner's own programs, remove one, or choose a program file or folder. */
    save(input: HelperInput): Promise<Envelope<HelperInfo[]>>
    remove(id: string): Promise<Envelope<HelperInfo[]>>
    pick(kind: 'file' | 'folder'): Promise<Envelope<string | null>>
  }
  /** What Chakra knows about the apps (kept in its database, not the cache): the CLI each runs, and the one data folder they share. Chakra window only. */
  registry: {
    apps(): Promise<Envelope<AppSetting[]>>
    /** A full path to run that app with, or '' to go back to the one it ships. */
    setCli(slug: string, cliPath: string): Promise<Envelope<AppSetting[]>>
    dataGet(): Promise<Envelope<DataLocation>>
    /** Allowed only while the current data folder is empty. */
    dataSet(path: string): Promise<Envelope<DataLocation>>
  }
  /** Theme and language. `set` is refused for embedded apps; `onChange` fires in every window after the shell changes them. */
  prefs: {
    get(): Promise<Envelope<Prefs>>
    set(patch: Partial<Prefs>): Promise<Envelope<Prefs>>
    onChange(cb: (prefs: Prefs) => void): () => void
  }
  /** The embedded app's own identity and the signed-in user. */
  session(): Promise<AppSession>
}

export type Theme = 'light' | 'dark'
/** Look and feel, kept by the CLI. Only the Chakra window changes it; every app reads it and follows changes live. */
export interface Prefs { theme: Theme; language: string }
/** Languages the Chakra window offers. An app without texts for the chosen language falls back to English. Add a language here, then add its texts to the window (renderer/strings.<code>.ts) and to each app. */
export const LANGUAGES: readonly { code: string; label: string }[] = [
  { code: 'en', label: 'English' },
  { code: 'hi', label: 'हिन्दी' },
  { code: 'ml', label: 'മലയാളം' }
]

/** `inside`: for a suite app (one tab that holds several apps), the member app showing now; the tab strip then offers a way back to the suite's home. */
export interface TabInfo { id: string; name: string; inside?: string }
/** `active` is an app id, or null for the launcher tab. */
/** A helper program of the variant (ComfyUI, audio.cpp): started and stopped from the Helpers view, never by an app. */
export interface HelperInfo { id: string; name: string; description: string; url: string | null; command: string; args: string[]; cwd: string; /** Set up for this machine by the variant: cannot be changed in the app. */ builtin: boolean; state: 'stopped' | 'starting' | 'running' | 'exited'; pid: number | null; exitCode: number | null }
/** An installed app as Chakra's registry holds it: `cli` is what it runs now (`cliPath` when chosen, else the one it ships). */
export interface AppSetting { slug: string; name: string; version: string; bundledCli: string; cliPath: string; cli: string; present: boolean }
/** The data folder every app of the variant shares; `empty` says whether it can be changed. */
export interface DataLocation { path: string; empty: boolean }
/** What the External apps form sends; `args` is one line of text. */
export interface HelperInput { id?: string; name: string; description?: string; command: string; args?: string; cwd?: string; url?: string }
export interface TabsState { tabs: TabInfo[]; active: string | null }
/** Height in px of the tab strip the shell draws; app views start below it. */
export const TAB_BAR_HEIGHT = 40
/** Open apps are kept alive in the background, so the number of tabs is capped. */
export const MAX_TABS = 8

/** Passed to the preload of an app that has a `main` module: its `window.electronAPI.invoke(channel, ...args)` then reaches that module. */
export const HOSTED_MAIN_FLAG = '--chakra-app-main'
export const IPC = { call: 'chakra:call', cliGet: 'chakra:cli:get', cliVerify: 'chakra:cli:verify', cliSave: 'chakra:cli:save', cliStatus: 'chakra:cli:status', cliChoose: 'chakra:cli:choose',
  appsList: 'chakra:apps:list', appsOpen: 'chakra:apps:open', appCall: 'chakra:app:call', appInvoke: 'chakra:app:invoke', appEvent: 'chakra:app:event', appContext: 'chakra:app:context', session: 'chakra:session',
  tabsState: 'chakra:tabs:state', tabsActivate: 'chakra:tabs:activate', tabsClose: 'chakra:tabs:close', tabsCloseAll: 'chakra:tabs:close-all',
  tabsHome: 'chakra:tabs:home', suiteMembers: 'chakra:suite:members', suiteOpen: 'chakra:suite:open',
  tabsChanged: 'chakra:tabs:changed', prefsChanged: 'chakra:prefs:changed',
  helpersList: 'chakra:helpers:list', helpersStart: 'chakra:helpers:start', helpersStop: 'chakra:helpers:stop', helpersLog: 'chakra:helpers:log', helpersSave: 'chakra:helpers:save', helpersRemove: 'chakra:helpers:remove', helpersPick: 'chakra:helpers:pick',
  registryApps: 'chakra:registry:apps', registrySetCli: 'chakra:registry:set-cli', registryDataGet: 'chakra:registry:data-get', registryDataSet: 'chakra:registry:data-set' } as const

declare global {
  interface Window {
    chakra?: ChakraApi
  }
}
