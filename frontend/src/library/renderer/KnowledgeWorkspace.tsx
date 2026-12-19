// Knowledge, the same in every Chakra app: the health of a company's knowledge level by level, its map, its stores (data, common, private and each employee's own),
// the people, and a chat to test what an employee knows. Chakra owns the operations (`knowledge.*`), Riddhi the data; an app only picks its company and adds its stores.
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Collapse,
  LinearProgress,
  createFilterOptions,
  FormControlLabel,
  MenuItem,
  Stack,
  Switch,
  Tab,
  Tabs,
  TextField,
  Typography
} from '@mui/material'
import { GraphExplorer, LoadingState, MarkdownBody, type GraphNode } from '@nikhilvijayakumar/prati'
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { KnowledgeGraph } from './KnowledgeGraph'
import { KnowledgeLayers } from './KnowledgeLayers'
import { WhoRuns } from './KnowledgeRun'
import { Templates, useTemplates } from './KnowledgeTemplates'
import {
  DataBrowser,
  DetailProvider,
  KnowledgeBrowser,
  MemoryBrowser,
  StoreStatus
} from './KnowledgeBrowse'
import {
  DataView,
  HealthProvider,
  HealthView,
  MemoryView,
  NetworkView,
  useHealth
} from './KnowledgeViews'
import {
  LookCtx,
  op,
  refreshKnowledge,
  TextCtx,
  useLoad,
  useT,
  useToast,
  useTransport,
  type KnowledgeLook,
  type KnowledgeSend
} from './knowledgeKit'
import { K } from './strings.knowledge'

export type { KnowledgeLook, KnowledgeSend }
/** What an app adds at the end of each store's card. */
const ExtraCtx = createContext<((store: Store) => ReactNode) | undefined>(undefined)

interface Kid {
  id: string
  label: string
  kind: string
  state: string
}
interface MapNode {
  id: string
  title: string
  kind: string
  body: string
  topics: string[]
  crumbs: { id: string; title: string }[]
  children: Kid[]
  links: { from: string; to: string; rel: string }[]
}
interface Person {
  id: string
  name: string
  role: string
  app: string
}

const FIRST = createFilterOptions<Person>({ limit: 50 })
const read = (id: string, as: string) => op<MapNode>('knowledge.open', as ? { id, as } : { id })

/** `id` '' is a level made of several roots at once (products: both companies' branches). */
const useLevel = (id: string, roots: string[], as: string) => {
  const [state, setState] = useState<{ key: string; node?: MapNode; error?: string }>({ key: '' })
  const key = `${id}|${roots.join(',')}|${as}`
  useEffect(() => {
    let live = true
    void (async () => {
      if (id) {
        const r = await read(id, as)
        const node = r.data ?? undefined
        if (live) setState({ key, node, error: r.isError ? r.statusMessage : '' })
        return
      }
      const rows = await Promise.all(roots.map((x) => read(x, as)))
      const kids = rows.flatMap((r) => r.data?.children ?? [])
      if (live)
        setState({
          key,
          node: {
            id: '',
            title: '',
            kind: 'topic',
            body: '',
            topics: [],
            crumbs: [],
            children: kids,
            links: []
          }
        })
    })()
    return () => {
      live = false
    }
  }, [key]) // eslint-disable-line react-hooks/exhaustive-deps
  return state.key === key ? state : { key }
}

const Graph = ({ roots, as = '' }: { roots: string[]; as?: string }) => {
  const t = useT()
  const [id, setId] = useState(roots.length === 1 ? roots[0] : '')
  const [picked, setPicked] = useState('')
  const level = useLevel(id, roots, as)
  const read1 = useLevel(picked, roots, as)
  if (level.error) return <Alert severity="error">{level.error}</Alert>
  const node = level.node
  if (!node) return <LoadingState />
  const nodes: GraphNode[] = [
    { id: node.id || 'root', kind: node.kind, label: node.title || t('know.tab.products') },
    ...node.children
  ]
  const edges = [
    ...node.children.map((c) => ({ from: node.id || 'root', to: c.id, rel: 'holds' })),
    ...node.links
  ]
  const go = (next: string) => {
    setId(next)
    setPicked('')
  }
  const parent =
    node.crumbs.length > 1 ? node.crumbs[node.crumbs.length - 2].id : roots.length > 1 ? '' : null
  const shown = picked ? read1.node : node.id ? node : undefined
  return (
    <Stack spacing={1} sx={{ py: 1 }}>
      <Stack direction="row" spacing={1} alignItems="center">
        <Chip label={`${node.children.length} ${t('know.inLevel')}`} />
        {parent !== null && id !== roots[0] && (
          <Button size="small" onClick={() => go(parent)}>
            {t('know.back')}
          </Button>
        )}
        <Typography variant="caption" color="text.secondary">
          {t('know.hint')}
        </Typography>
      </Stack>
      <Stack direction={{ xs: 'column', lg: 'row' }} spacing={2} alignItems="flex-start">
        <Box sx={{ flex: 1, minWidth: 0, width: '100%' }}>
          <GraphExplorer
            nodes={nodes}
            edges={edges}
            layout="force"
            selectedId={picked || node.id || 'root'}
            onSelect={(n) => n.id !== 'root' && setPicked(n.id)}
            onDrill={(n) => n.id !== 'root' && go(n.id)}
            height={480}
          />
        </Box>
        <Box sx={{ width: { xs: '100%', lg: 400 }, maxHeight: 480, overflow: 'auto' }}>
          {shown && (
            <Stack spacing={1}>
              <Typography variant="subtitle1">{shown.title}</Typography>
              {shown.topics.length > 0 && (
                <Typography variant="caption" color="text.secondary">
                  {shown.topics.join(' · ')}
                </Typography>
              )}
              {picked && picked !== id && (
                <Button
                  size="small"
                  variant="outlined"
                  sx={{ alignSelf: 'flex-start' }}
                  onClick={() => go(picked)}
                >
                  {t('know.openLevel')}
                </Button>
              )}
              {shown.body && <MarkdownBody content={shown.body} linkMode="text" />}
            </Stack>
          )}
        </Box>
      </Stack>
    </Stack>
  )
}

interface Doc {
  file: string
  title: string
  status: string
  by: string
  from: string[]
  updated: string
  body: string
}
interface Store {
  id: string
  title: string
  app: string
  archived: boolean
  people: Record<string, Doc[]>
  stale: boolean
  scope?: string
  purpose: string
  needs: string[]
  roles: string[]
  owners: string[]
  data: Doc[]
  common: Doc[]
  internal: Doc[]
  private: Record<string, Doc[]>
}
interface StoreList {
  stores: Store[]
  roles: string[]
  employees: Person[]
}

/** A document. Changing or removing it asks for a reason, which the suite keeps with the old text. */
const DocRow = ({
  doc,
  store,
  area,
  onDone
}: {
  doc: Doc
  store: string
  area: string
  onDone: () => unknown
}) => {
  const t = useT()
  const toast = useToast()
  const [open, setOpen] = useState(false)
  const [edit, setEdit] = useState(false)
  const [text, setText] = useState(doc.body)
  const [reason, setReason] = useState('')
  const send = async (body: string) => {
    const r = await op('knowledge.override', { store, area, file: doc.file, reason, text: body })
    if (r.isError) return toast.show(r.statusMessage || t('common.failed'), 'error')
    setEdit(false)
    setReason('')
    await onDone()
  }
  return (
    <Box>
      {toast.node}
      <Typography variant="body2" sx={{ cursor: 'pointer' }} onClick={() => setOpen(!open)}>
        {doc.title}
      </Typography>
      <Collapse in={open} unmountOnExit>
        {doc.from.length > 0 && (
          <Typography
            variant="caption"
            color="text.secondary"
          >{`${t('know.derive.from')}: ${doc.from.join(' · ')}`}</Typography>
        )}
        <MarkdownBody content={doc.body} linkMode="text" />
        {edit ? (
          <Stack spacing={1} sx={{ pt: 1 }}>
            <TextField
              size="small"
              multiline
              minRows={4}
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
            <TextField
              size="small"
              label={t('know.override.reason')}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
            <Stack direction="row" spacing={1}>
              <Button
                size="small"
                variant="contained"
                disabled={!reason.trim() || !text.trim()}
                onClick={() => void send(text)}
              >
                {t('know.override.replace')}
              </Button>
              <Button
                size="small"
                color="error"
                disabled={!reason.trim()}
                onClick={() => void send('')}
              >
                {t('know.override.remove')}
              </Button>
              <Button size="small" onClick={() => setEdit(false)}>
                {t('common.cancel')}
              </Button>
            </Stack>
          </Stack>
        ) : (
          <Button size="small" onClick={() => setEdit(true)}>
            {t('know.override.open')}
          </Button>
        )}
      </Collapse>
    </Box>
  )
}

/** Add data to a store by hand. */
const AddData = ({ store, onDone }: { store: string; onDone: () => unknown }) => {
  const t = useT()
  const toast = useToast()
  const [title, setTitle] = useState('')
  const [text, setText] = useState('')
  const own = useTemplates(store).data?.templates.find((x) => x.kind === 'data')
  const save = async () => {
    const r = await op<{ missing: string[] }>('knowledge.dataSave', { store, title, text })
    if (r.isError) return toast.show(r.statusMessage || t('common.failed'), 'error')
    if (r.data?.missing?.length)
      toast.show(`${t('know.tpl.missing')}: ${r.data.missing.join(', ')}`, 'error')
    setTitle('')
    setText('')
    await onDone()
  }
  return (
    <Stack spacing={1}>
      {toast.node}
      <TextField
        size="small"
        label={t('know.chat.title')}
        value={title}
        onChange={(e) => setTitle(e.target.value)}
      />
      <TextField
        size="small"
        multiline
        minRows={2}
        label={t('know.stores.text')}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      {own && !text && (
        <Button size="small" sx={{ alignSelf: 'flex-start' }} onClick={() => setText(own.skeleton)}>
          {`${t('know.tpl.start')}: ${own.name}`}
        </Button>
      )}
      <Button
        variant="outlined"
        sx={{ alignSelf: 'flex-start' }}
        disabled={!title.trim() || !text.trim()}
        onClick={() => void save()}
      >
        {t('know.save')}
      </Button>
    </Stack>
  )
}

interface Run {
  id: string
  store: string
  kind: string
  employee: string
  role?: string
  title: string
  project_id: string
  status: string
  note: string
  done: number
  total: number
  steps: { title: string; status: string }[]
}

/** Open a knowledge project for this store: common knowledge, or one role's own, with the roles that add their points first. */
const Start = ({
  store,
  employeeId,
  kind,
  roles,
  onDone
}: {
  store: string
  employeeId?: string
  kind?: 'private' | 'employee' | 'memory'
  roles: string[]
  onDone: () => unknown
}) => {
  const t = useT()
  const toast = useToast()
  const [title, setTitle] = useState('')
  const [focus, setFocus] = useState('')
  const [who, setWho] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const make = async () => {
    setBusy(true)
    const r = await op<{ run: { id: string } }>('knowledge.start', {
      store,
      title,
      focus,
      contributors: who,
      kind: kind ?? 'common',
      employeeId
    })
    if (r.isError || !r.data) {
      setBusy(false)
      return toast.show(r.statusMessage || t('common.failed'), 'error')
    }
    setTitle('')
    setFocus('')
    setWho([])
    await onDone()
    // the project runs on by itself until it is live, stopped or waiting; nobody has to press anything
    for (let i = 0; i < 6; i++) {
      const g = await op<{ run: { status: string } }>('knowledge.flowRun', { runId: r.data.run.id })
      await onDone()
      if (g.isError) {
        toast.show(g.statusMessage || t('common.failed'), 'error')
        break
      }
      if (!['ready', 'running'].includes(g.data?.run.status ?? '')) break
    }
    setBusy(false)
  }
  return (
    <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
      {toast.node}
      <TextField
        size="small"
        label={t('know.derive.title')}
        value={title}
        onChange={(e) => setTitle(e.target.value)}
      />
      <TextField
        size="small"
        sx={{ minWidth: 200 }}
        label={t('know.derive.focus')}
        value={focus}
        onChange={(e) => setFocus(e.target.value)}
      />
      <Autocomplete
        multiple
        size="small"
        sx={{ minWidth: 260 }}
        options={roles}
        value={who}
        onChange={(_, v) => setWho(v)}
        renderInput={(p) => <TextField {...p} label={t('know.flow.contributors')} />}
      />
      <Button variant="contained" disabled={busy || !title.trim()} onClick={() => void make()}>
        {t(busy ? 'know.derive.working' : 'know.flow.start')}
      </Button>
    </Stack>
  )
}

const RunRow = ({ run, onDone }: { run: Run; onDone: () => unknown }) => {
  const t = useT()
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const go = async () => {
    setBusy(true)
    const r = await op('knowledge.flowRun', { runId: run.id })
    setBusy(false)
    if (r.isError) toast.show(r.statusMessage || t('common.failed'), 'error')
    await onDone()
  }
  const open = !['live', 'failed'].includes(run.status)
  return (
    <Box>
      {toast.node}
      <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
        <Typography
          variant="body2"
          sx={{ flex: 1 }}
        >{`${run.title}${run.role ? ` · ${run.role}` : ''}`}</Typography>
        <Chip size="small" label={`${run.done}/${run.total}`} />
        <Chip
          size="small"
          color={
            run.status === 'live'
              ? 'success'
              : run.status === 'running' || run.status === 'ready'
                ? 'info'
                : 'warning'
          }
          label={t(`know.flow.${run.status}`)}
        />
        {open && (
          <Button size="small" disabled={busy} onClick={() => void go()}>
            {t(busy ? 'know.derive.working' : 'know.flow.run')}
          </Button>
        )}
      </Stack>
      <Stack direction="row" spacing={0.5} flexWrap="wrap" useFlexGap sx={{ pt: 0.5 }}>
        {run.steps.map((x, i) => (
          <Chip
            key={i}
            size="small"
            variant="outlined"
            color={x.status === 'done' ? 'success' : 'default'}
            label={x.title}
          />
        ))}
      </Stack>
      {run.note && (
        <Typography variant="caption" color="text.secondary">
          {run.note}
        </Typography>
      )}
    </Box>
  )
}

interface FlowConfig {
  division_id: string
  owner: string
  app: string
  project_id: string
}
interface FlowOptions {
  divisions: { id: string; name: string; app: string; roles: string[] }[]
  configs: FlowConfig[]
  projects: { id: string; name: string; app: string }[]
}

/** The division that makes knowledge, chosen once; Samanvaya then holds the workflow and Yojana the projects. */
const FlowSetup = ({
  options,
  app,
  onDone
}: {
  options: FlowOptions
  app: string
  onDone: () => unknown
}) => {
  const t = useT()
  const toast = useToast()
  const config = options.configs.find((c) => c.app === app) ?? null
  const divisions = options.divisions.filter((d) => d.app === app)
  const [open, setOpen] = useState(!config)
  const [div, setDiv] = useState(divisions.find((d) => d.id === config?.division_id) ?? null)
  const [owner, setOwner] = useState(config?.owner ?? 'Virtual CEO')
  const save = async () => {
    const r = await op('knowledge.flowSetup', { divisionId: div?.id, owner })
    if (r.isError) return toast.show(r.statusMessage || t('common.failed'), 'error')
    setOpen(false)
    await onDone()
  }
  const roles = div?.roles ?? []
  return (
    <Card variant="outlined">
      {toast.node}
      <CardContent sx={{ py: 1 }}>
        <Stack direction="row" spacing={1} alignItems="center">
          <Typography variant="subtitle2" sx={{ flex: 1 }}>
            {config
              ? `${t('know.flow.setup')}: ${divisions.find((d) => d.id === config.division_id)?.name ?? ''} · ${config.owner}`
              : t('know.flow.needSetup')}
          </Typography>
          <Button size="small" onClick={() => setOpen(!open)}>
            {t('know.flow.change')}
          </Button>
        </Stack>
        {config && (
          <WhoRuns
            app={app}
            config={config as never}
            roles={divisions.find((d) => d.id === config.division_id)?.roles ?? []}
            onDone={onDone}
          />
        )}
        <Collapse in={open} unmountOnExit>
          <Stack spacing={1} sx={{ pt: 1 }}>
            <Typography variant="caption" color="text.secondary">
              {t('know.flow.setupNote')}
            </Typography>
            <Autocomplete
              size="small"
              options={divisions}
              getOptionLabel={(d) => d.name}
              value={div}
              onChange={(_, v) => setDiv(v)}
              renderInput={(p) => <TextField {...p} label={t('know.flow.division')} />}
            />
            <Autocomplete
              size="small"
              options={roles}
              value={owner || null}
              onChange={(_, v) => setOwner(v ?? '')}
              renderInput={(p) => <TextField {...p} label={t('know.flow.owner')} />}
            />
            <Button
              variant="contained"
              sx={{ alignSelf: 'flex-start' }}
              disabled={!div || !owner}
              onClick={() => void save()}
            >
              {t('know.flow.save')}
            </Button>
          </Stack>
        </Collapse>
      </CardContent>
    </Card>
  )
}

const slug = (x: string): string =>
  x
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')

const StoreCard = ({
  store,
  roles,
  employees,
  apps,
  runs,
  onDone
}: {
  store: Store
  roles: string[]
  employees: Person[]
  apps: string[]
  runs: Run[]
  onDone: () => unknown
}) => {
  const t = useT()
  const extras = useContext(ExtraCtx)
  const toast = useToast()
  const [open, setOpen] = useState(false)
  const members = store.roles.includes('all') ? roles : store.roles
  const setRoles = async (next: string[]) => {
    const r = await op('knowledge.storeSave', { store: store.id, roles: next })
    if (r.isError) return toast.show(r.statusMessage || t('common.failed'), 'error')
    await onDone()
  }
  const setOwners = async (next: string[]) => {
    const r = await op('knowledge.storeSave', { store: store.id, owners: next })
    if (r.isError) return toast.show(r.statusMessage || t('common.failed'), 'error')
    await onDone()
  }
  return (
    <Card variant="outlined">
      {toast.node}
      <CardContent sx={{ py: 1 }}>
        <Stack
          direction="row"
          spacing={1}
          alignItems="center"
          flexWrap="wrap"
          useFlexGap
          sx={{ cursor: 'pointer' }}
          onClick={() => setOpen(!open)}
        >
          <Typography variant="subtitle1" sx={{ width: 160 }}>
            {store.title}
          </Typography>
          <Chip size="small" label={`${store.data.length} ${t('know.data.docs')}`} />
          <Chip
            size="small"
            color="info"
            label={`${store.common.length} ${t('know.stores.common')}`}
          />
          <Chip
            size="small"
            variant="outlined"
            label={`${Object.values(store.private).reduce((n, d) => n + d.length, 0)} ${t('know.stores.private')}`}
          />
          {store.archived && <Chip size="small" label={t('know.stores.archived')} />}
          {store.stale && <Chip size="small" color="warning" label={t('know.stores.stale')} />}
        </Stack>
        <Collapse in={open} unmountOnExit>
          <Stack spacing={1.5} sx={{ pt: 1 }}>
            <Typography variant="body2">{store.purpose}</Typography>
            {!store.app && (
              <Autocomplete
                size="small"
                options={apps}
                value={null}
                onChange={(_, v) =>
                  v && void op('knowledge.storeSave', { store: store.id, app: v }).then(onDone)
                }
                renderInput={(p) => <TextField {...p} label={t('know.stores.assign')} />}
              />
            )}
            {store.id.endsWith('-common') && (
              <Button
                size="small"
                sx={{ alignSelf: 'flex-start' }}
                onClick={() => void op('knowledge.peopleData', { store: store.id }).then(onDone)}
              >
                {t('know.stores.peopleData')}
              </Button>
            )}
            <Box>
              <Typography variant="overline">{t('know.stores.needs')}</Typography>
              {store.needs.map((n) => (
                <Typography key={n} variant="body2">{`• ${n}`}</Typography>
              ))}
            </Box>
            <Autocomplete
              multiple
              size="small"
              options={roles}
              value={store.roles.includes('all') ? [] : store.roles}
              onChange={(_, v) => void setRoles(v)}
              renderInput={(p) => (
                <TextField
                  {...p}
                  label={t('know.stores.roles')}
                  placeholder={store.roles.includes('all') ? t('know.stores.everyone') : ''}
                />
              )}
            />
            <Autocomplete
              multiple
              size="small"
              options={roles}
              value={store.owners}
              onChange={(_, v) => void setOwners(v)}
              renderInput={(p) => <TextField {...p} label={t('know.stores.owners')} />}
            />
            <Templates store={store.id} />
            <Typography variant="overline">{t('know.stores.data')}</Typography>
            {store.data.map((d) => (
              <DocRow key={d.file} doc={d} store={store.id} area="data" onDone={onDone} />
            ))}
            <AddData store={store.id} onDone={onDone} />
            <Typography variant="overline">{t('know.stores.commonTitle')}</Typography>
            {store.common.map((d) => (
              <DocRow key={d.file} doc={d} store={store.id} area="common" onDone={onDone} />
            ))}
            <Start store={store.id} roles={members} onDone={onDone} />
            {runs
              .filter((r) => r.kind === 'common')
              .map((r) => (
                <RunRow key={r.id} run={r} onDone={onDone} />
              ))}
            <Typography variant="overline">{t('know.stores.internalTitle')}</Typography>
            <Typography variant="caption" color="text.secondary">
              {t('know.stores.internalNote')}
            </Typography>
            {store.internal.map((d) => (
              <DocRow key={d.file} doc={d} store={store.id} area="private" onDone={onDone} />
            ))}
            <Start store={store.id} kind="private" roles={members} onDone={onDone} />
            {runs
              .filter((r) => r.kind === 'private')
              .map((r) => (
                <RunRow key={r.id} run={r} onDone={onDone} />
              ))}
            <Typography variant="overline">{t('know.stores.employeesTitle')}</Typography>
            <Typography variant="caption" color="text.secondary">
              {t('know.stores.employeesNote')}
            </Typography>
            {employees.map((e) => (
              <Stack key={e.id} spacing={0.5} sx={{ pl: 1, borderLeft: 2, borderColor: 'divider' }}>
                <Typography variant="subtitle2">{`${e.name} · ${e.role}`}</Typography>
                {(store.people[e.id] ?? []).map((d) => (
                  <DocRow
                    key={d.file}
                    doc={d}
                    store={store.id}
                    area={`employees/${e.id}`}
                    onDone={onDone}
                  />
                ))}
                <Start
                  store={store.id}
                  kind="employee"
                  employeeId={e.id}
                  roles={members.filter((x) => x !== e.role)}
                  onDone={onDone}
                />
                <Start
                  store={store.id}
                  kind="memory"
                  employeeId={e.id}
                  roles={[]}
                  onDone={onDone}
                />
                {runs
                  .filter((r) => r.employee === e.id)
                  .map((r) => (
                    <RunRow key={r.id} run={r} onDone={onDone} />
                  ))}
              </Stack>
            ))}
            {extras?.(store)}
          </Stack>
        </Collapse>
      </CardContent>
    </Card>
  )
}

/** An owner decides how many stores there are: a product, a team or a project may have its own, with its own owners and members. */
const AddStore = ({
  roles,
  app,
  onDone
}: {
  roles: string[]
  app: string
  onDone: () => unknown
}) => {
  const t = useT()
  const toast = useToast()
  const [open, setOpen] = useState(false)
  const [f, setF] = useState({ title: '', purpose: '', scope: 'app', needs: '' })
  const [owners, setOwners] = useState<string[]>([])
  const [members, setMembers] = useState<string[]>([])
  const make = async () => {
    const r = await op('knowledge.storeDefine', {
      stores: [
        {
          id: `${slug(app)}-${slug(f.title)}`,
          app,
          title: f.title,
          purpose: f.purpose,
          scope: f.scope,
          needs: f.needs
            .split('\n')
            .map((x) => x.trim())
            .filter(Boolean),
          owners,
          roles: members
        }
      ]
    })
    if (r.isError) return toast.show(r.statusMessage || t('common.failed'), 'error')
    setOpen(false)
    setF({ title: '', purpose: '', scope: 'app', needs: '' })
    await onDone()
  }
  if (!open)
    return (
      <Button size="small" sx={{ alignSelf: 'flex-start' }} onClick={() => setOpen(true)}>
        {t('know.stores.add')}
      </Button>
    )
  return (
    <Card variant="outlined">
      <CardContent>
        {toast.node}
        <Stack spacing={1}>
          <TextField
            size="small"
            label={t('know.stores.addTitle')}
            value={f.title}
            onChange={(e) => setF({ ...f, title: e.target.value })}
          />
          <TextField
            size="small"
            label={t('know.stores.addPurpose')}
            value={f.purpose}
            onChange={(e) => setF({ ...f, purpose: e.target.value })}
          />
          <TextField
            size="small"
            select
            label={t('know.stores.addScope')}
            value={f.scope}
            onChange={(e) => setF({ ...f, scope: e.target.value })}
          >
            {['company', 'team', 'app', 'project'].map((x) => (
              <MenuItem key={x} value={x}>
                {x}
              </MenuItem>
            ))}
          </TextField>
          <TextField
            size="small"
            multiline
            minRows={2}
            label={t('know.stores.addNeeds')}
            value={f.needs}
            onChange={(e) => setF({ ...f, needs: e.target.value })}
          />
          <Autocomplete
            multiple
            size="small"
            options={roles}
            value={owners}
            onChange={(_, v) => setOwners(v)}
            renderInput={(p) => <TextField {...p} label={t('know.stores.owners')} />}
          />
          <Autocomplete
            multiple
            size="small"
            options={roles}
            value={members}
            onChange={(_, v) => setMembers(v)}
            renderInput={(p) => (
              <TextField
                {...p}
                label={t('know.stores.roles')}
                placeholder={t('know.stores.everyone')}
              />
            )}
          />
          <Stack direction="row" spacing={1}>
            <Button variant="contained" disabled={!f.title.trim()} onClick={() => void make()}>
              {t('know.stores.addMake')}
            </Button>
            <Button onClick={() => setOpen(false)}>{t('common.cancel')}</Button>
          </Stack>
        </Stack>
      </CardContent>
    </Card>
  )
}

/** A project's knowledge store, made from its Yojana record; pressing again refreshes the data. */
const ProjectStores = ({
  projects,
  onDone
}: {
  projects: { id: string; name: string }[]
  onDone: () => unknown
}) => {
  const t = useT()
  const toast = useToast()
  const [pick, setPick] = useState<{ id: string; name: string } | null>(null)
  const make = async () => {
    const r = await op('knowledge.projectStore', { projectId: pick?.id })
    if (r.isError) return toast.show(r.statusMessage || t('common.failed'), 'error')
    await onDone()
  }
  if (projects.length === 0) return null
  return (
    <Stack direction="row" spacing={1} alignItems="center">
      {toast.node}
      <Autocomplete
        size="small"
        sx={{ width: 320 }}
        options={projects}
        getOptionLabel={(x) => x.name}
        value={pick}
        onChange={(_, v) => setPick(v)}
        renderInput={(p) => <TextField {...p} label={t('know.stores.project')} />}
      />
      <Button variant="outlined" disabled={!pick} onClick={() => void make()}>
        {t('know.stores.projectMake')}
      </Button>
    </Stack>
  )
}

/** The app's stores, defined once. Each has data, common knowledge derived from it, and the private knowledge of each role in it. */
/** The stores, made first if they do not exist yet. */
// the store settings only (no documents, no employees): the documents of a store are read when it is opened
const useStores = (app: string) => useLoad<StoreList>('knowledge.storeList', { app, light: true })

const Stores = ({ app, only }: { app: string; only: string[] }) => {
  const t = useT()
  const { data, error, reload } = useStores(app)
  const flow = useLoad<FlowOptions>('knowledge.flowOptions')
  const runs = useLoad<{ runs: Run[] }>('knowledge.flowList', { app })
  if (!app) return <Alert severity="info">{t('know.company.pick')}</Alert>
  if (error || flow.error) return <Alert severity="error">{error || flow.error}</Alert>
  if (!data || !flow.data) return <LoadingState />
  const all = async () => {
    await reload()
    await runs.reload()
    await flow.reload()
  }
  return (
    <Stack spacing={1} sx={{ py: 1 }}>
      <Typography variant="body2" color="text.secondary">
        {t('know.stores.note')}
      </Typography>
      <FlowSetup key={app} options={flow.data} app={app} onDone={all} />
      <Starter
        app={app}
        owner={flow.data.configs.find((c) => c.app === app)?.owner ?? ''}
        have={data.stores.filter((x) => x.app === app).length}
        onDone={all}
      />
      <AddStore roles={data.roles} app={app} onDone={all} />
      <ProjectStores projects={flow.data.projects.filter((x) => x.app === app)} onDone={all} />
      {data.stores
        .filter((x) => (x.app === app || !x.app) && inScope(x.id, only))
        .map((x) => (
          <StoreCard
            key={x.id}
            store={x}
            roles={data.roles}
            employees={data.employees.filter((e) => e.app === x.app)}
            apps={
              flow.data?.divisions.map((d) => d.app).filter((a, i, l) => l.indexOf(a) === i) ?? []
            }
            runs={(runs.data?.runs ?? []).filter((r) => r.store === x.id)}
            onDone={all}
          />
        ))}
    </Stack>
  )
}

interface Said {
  who: string
  text: string
  at: string
}

const SaveData = ({
  text,
  app,
  onSaved
}: {
  text: string
  app: string
  onSaved: (to: string) => void
}) => {
  const t = useT()
  const toast = useToast()
  const stores = useStores(app)
  const [open, setOpen] = useState(false)
  const [store, setStore] = useState<{ id: string; title: string } | null>(null)
  const [title, setTitle] = useState('')
  const save = async () => {
    const r = await op<{ saved: string }>('knowledge.dataSave', { store: store?.id, title, text })
    if (r.isError) return toast.show(r.statusMessage || t('common.failed'), 'error')
    setOpen(false)
    onSaved(r.data?.saved ?? '')
  }
  if (!open)
    return (
      <Button size="small" sx={{ alignSelf: 'flex-start' }} onClick={() => setOpen(true)}>
        {t('know.chat.saveAs')}
      </Button>
    )
  return (
    <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
      {toast.node}
      <Autocomplete
        size="small"
        sx={{ width: 220 }}
        options={(stores.data?.stores ?? []).filter((x) => x.app === app)}
        getOptionLabel={(x) => x.title}
        value={store}
        onChange={(_, v) => setStore(v)}
        renderInput={(p) => <TextField {...p} label={t('know.chat.store')} />}
      />
      <TextField
        size="small"
        label={t('know.chat.title')}
        value={title}
        onChange={(e) => setTitle(e.target.value)}
      />
      <Button variant="contained" disabled={!store || !title.trim()} onClick={() => void save()}>
        {t('know.save')}
      </Button>
    </Stack>
  )
}

/** Ask the map (as the CEO, or as one person, who knows only their own view); what is worth keeping can be saved as data. */
const Chat = ({ app }: { app: string }) => {
  const t = useT()
  const flow = useLoad<FlowOptions>('knowledge.flowOptions')
  const owner = flow.data?.configs.find((c) => c.app === app)?.owner ?? ''
  const [deep, setDeep] = useState(false)
  const toast = useToast()
  const [as, setAs] = useState('')
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [msgs, setMsgs] = useState<Said[] | null>(null)
  const { data } = useLoad<{ people: Person[] }>('knowledge.people', { id: '', app })
  const old = useLoad<{ messages: Said[] }>('knowledge.chatList')
  const said = msgs ?? old.data?.messages ?? []
  const people = (data?.people ?? []).filter((p) => !app || p.app === app)
  const send = async () => {
    setBusy(true)
    const r = await op<{ messages: Said[] }>('knowledge.chat', {
      text,
      deep,
      ...(as ? { as } : { role: owner, app })
    })
    setBusy(false)
    if (r.isError) return toast.show(r.statusMessage || t('common.failed'), 'error')
    setText('')
    setMsgs(r.data?.messages ?? [])
  }
  return (
    <Stack spacing={1} sx={{ py: 1 }}>
      {toast.node}
      <Autocomplete
        size="small"
        options={people}
        filterOptions={FIRST}
        getOptionLabel={(p) => `${p.name} · ${p.role}`}
        isOptionEqualToValue={(a, b) => a.id === b.id}
        value={people.find((p) => p.id === as) ?? null}
        onChange={(_, v) => setAs(v?.id ?? '')}
        renderInput={(p) => (
          <TextField {...p} label={t('know.chat.as')} placeholder={t('know.chat.ceo')} />
        )}
      />
      <FormControlLabel
        control={<Switch checked={deep} onChange={(e) => setDeep(e.target.checked)} />}
        label={t('know.chat.deep')}
      />
      <Stack spacing={1} sx={{ maxHeight: 420, overflow: 'auto' }}>
        {said.map((m, i) => (
          <Stack key={i} spacing={0.5} sx={{ pl: m.who === 'person' ? 6 : 0 }}>
            <Typography variant="caption" color="text.secondary">
              {m.at}
            </Typography>
            <MarkdownBody content={m.text} linkMode="text" />
            <SaveData
              text={m.text}
              app={app}
              onSaved={(to) => toast.show(`${t('know.chat.saved')} ${to}`, 'success')}
            />
          </Stack>
        ))}
      </Stack>
      <Stack direction="row" spacing={1}>
        <TextField
          size="small"
          fullWidth
          multiline
          label={t('know.chat.ask')}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <Button
          variant="contained"
          disabled={busy || !text.trim() || (!as && !owner)}
          onClick={() => void send()}
        >
          {t('know.chat.send')}
        </Button>
      </Stack>
    </Stack>
  )
}

const People = ({ app }: { app: string }) => {
  const t = useT()
  const [as, setAs] = useState('')
  const { data } = useLoad<{ people: Person[]; knows: string; starts: string[] }>(
    'knowledge.people',
    { id: as, app }
  )
  const people = (data?.people ?? []).filter((p) => !app || p.app === app)
  return (
    <Stack spacing={1} sx={{ py: 1 }}>
      <Autocomplete
        size="small"
        options={people}
        filterOptions={FIRST}
        getOptionLabel={(p) => `${p.name} · ${p.role}`}
        isOptionEqualToValue={(a, b) => a.id === b.id}
        value={people.find((p) => p.id === as) ?? null}
        onChange={(_, v) => setAs(v?.id ?? '')}
        renderInput={(p) => <TextField {...p} label={t('know.viewAs')} />}
      />
      {!as && (
        <Typography variant="body2" color="text.secondary">
          {t('know.everything')}
        </Typography>
      )}
      {as && data?.knows && (
        <Box sx={{ maxHeight: 200, overflow: 'auto' }}>
          <MarkdownBody content={data.knows} linkMode="text" />
        </Box>
      )}
      {as && <Graph key={as} roots={['company']} as={as} />}
    </Stack>
  )
}

/** A neutral set of stores to start from. An app, or an owner, adds the rest. The company's owner role owns them all. */
const STARTER = [
  {
    id: 'common',
    scope: 'company',
    title: 'Common',
    purpose:
      'What every employee of the company shares: who works here, their roles, designations and divisions.',
    needs: ['Employees: name, role, designation', 'Divisions and who is in them']
  },
  {
    id: 'company',
    scope: 'company',
    title: 'Company',
    purpose: 'What the company is and wants: vision, goals, structure and how we work.',
    needs: [
      'Vision and goals',
      'What the company does',
      'How we work: process, meetings, verification'
    ]
  },
  {
    id: 'operations',
    scope: 'company',
    title: 'Operations',
    purpose: 'How work moves: the divisions, their workflows, projects and orders.',
    needs: ['Divisions and their teams', 'Workflows and their steps', 'Projects and their progress']
  },
  {
    id: 'team',
    scope: 'team',
    title: 'Team',
    purpose: 'Who the people are: roles, who owns what, who answers to whom.',
    needs: ['Roles and responsibilities', 'Reporting lines']
  },
  {
    id: 'products',
    scope: 'app',
    title: 'Products',
    purpose: 'Each product: what it is, its state, its owner and what it waits for.',
    needs: ['Product reports', 'Readiness and dependencies']
  }
]

const Starter = ({
  app,
  owner,
  have,
  onDone
}: {
  app: string
  owner: string
  have: number
  onDone: () => unknown
}) => {
  const t = useT()
  const toast = useToast()
  if (have > 0 || !owner) return null
  const add = async () => {
    const r = await op('knowledge.storeDefine', {
      stores: STARTER.map((x) => ({ ...x, id: `${slug(app)}-${x.id}`, app, owners: [owner] }))
    })
    if (r.isError) return toast.show(r.statusMessage || t('common.failed'), 'error')
    await onDone()
  }
  return (
    <Alert
      severity="info"
      action={
        <Button size="small" onClick={() => void add()}>
          {t('know.starter.add')}
        </Button>
      }
    >
      {toast.node}
      {t('know.starter.note')}
    </Alert>
  )
}

/** Knowledge for every app: pick the company (a Samanvaya app), then see its health, map, stores, people and chat. Each app taps its own; nobody builds this twice. */
/** A store is in scope when no scope is given, or its id is, or ends with, one of the names (a company's stores are `<company>-<name>`). */
const inScope = (id: string, only: string[]): boolean =>
  only.length === 0 || only.some((n) => id === n || id.endsWith(`-${n}`))

export type KnowledgeTab =
  | 'layers'
  | 'health'
  | 'map'
  | 'data'
  | 'knowledge'
  | 'memory'
  | 'browse'
  | 'stores'
  | 'manage'
  | 'people'
  | 'chat'
/** What an app's own screens are given: the company, the stores in scope, and the way to Chakra. */
export interface KnowledgeContext {
  app: string
  stores: string[]
  send: KnowledgeSend
}

/**
 * One screen cannot fit every app, so an app builds on this one instead of beside it:
 * `tabs` add its own screens, `hide` drops built-in tabs, `replace` swaps a built-in tab for its own (given the standard one to wrap),
 * `storeExtras` adds its own actions to each store's card, and `texts` changes or translates the words.
 * The parts (`HealthView`, `Stores`, `Chat`, `People`, `Graph`) are exported to compose a screen from.
 */
export interface KnowledgeProps {
  /** The company (a Samanvaya app). Omit to pick one. */
  app?: string
  /** Show only these stores (by name, e.g. `['operations']`): a page of an app that has its own knowledge. */
  stores?: string[]
  /** How to reach Chakra, for an app hosted in its own window. The Chakra window needs none. */
  send?: KnowledgeSend
  tabs?: { id: string; label: string; render: (c: KnowledgeContext) => ReactNode }[]
  hide?: KnowledgeTab[]
  /** Shown above the store list on the Stores tab: an app's own buttons to start or update its data and knowledge. */
  storesBar?: (c: KnowledgeContext) => ReactNode
  replace?: Partial<
    Record<KnowledgeTab, (c: KnowledgeContext & { standard: ReactNode }) => ReactNode>
  >
  storeExtras?: (
    store: { id: string; title: string; app: string; scope?: string; owners: string[] },
    c: KnowledgeContext
  ) => ReactNode
  texts?: Record<string, string>
  /** Colours, link styles, node layout, canvas size, health thresholds and extra links: see `KnowledgeLook`. */
  look?: KnowledgeLook
}

export {
  Graph,
  HealthView,
  Stores,
  Chat,
  People,
  DataView,
  MemoryView,
  NetworkView,
  DataBrowser,
  KnowledgeBrowser,
  MemoryBrowser,
  StoreStatus
}

// Health, then the three kinds of content (data, knowledge, memory), the stores with their status, and the chat. People are not a tab: their own knowledge and memory sit with the stores they work in.
// Map, Read and People are still exported and can be added back through `tabs`.
const BUILT_IN: [KnowledgeTab, string][] = [
  ['layers', 'know.tab.layers'],
  ['knowledge', 'know.tab.knowledge'],
  ['memory', 'know.tab.memory'],
  ['chat', 'know.tab.chat'],
  ['manage', 'know.tab.manage']
]

/** The settings of the company's knowledge: who makes it (harness and models) and the stores it has. Loaded only when this tab is open. */
const ManageTab = ({ app }: { app: string }) => {
  const t = useT()
  const { data, error, reload } = useStores(app)
  const flow = useLoad<FlowOptions>('knowledge.flowOptions')
  if (!app) return <Alert severity="info">{t('know.company.pick')}</Alert>
  if (error || flow.error) return <Alert severity="error">{error || flow.error}</Alert>
  if (!data || !flow.data) return <LoadingState />
  const all = async () => {
    await reload()
    await flow.reload()
  }
  return (
    <Stack spacing={1} sx={{ py: 1 }}>
      <FlowSetup key={app} options={flow.data} app={app} onDone={all} />
      <Starter
        app={app}
        owner={flow.data.configs.find((c) => c.app === app)?.owner ?? ''}
        have={data.stores.filter((x) => x.app === app).length}
        onDone={all}
      />
      <AddStore roles={data.roles} app={app} onDone={all} />
    </Stack>
  )
}

/** Bring the app's knowledge data up to date from what it is made of (Samanvaya's people and workflows, its Yojana projects), and hand new data over as knowledge to build on. Every app gets it; an app with its own data supplies `storesBar` and calls the same operation. */
const UpdateBar = ({ app }: { app: string }) => {
  const t = useT()
  const { reload } = useHealth(app, [])
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ error: boolean; text: string } | null>(null)
  if (!app) return null
  const go = async () => {
    setBusy(true)
    const r = await op<{ sources: Record<string, { error?: string }> }>('knowledge.update', { app })
    const bad = Object.entries(r.data?.sources ?? {}).filter(([, v]) => v.error)
    setNote(
      r.isError || bad.length
        ? {
            error: true,
            text: r.isError ? r.statusMessage : bad.map(([k, v]) => `${k}: ${v.error}`).join('; ')
          }
        : { error: false, text: t('know.update.done') }
    )
    setBusy(false)
    await reload()
  }
  return (
    <Stack spacing={1} sx={{ py: 1 }}>
      <Stack direction="row" spacing={1} alignItems="center">
        <Button variant="contained" size="small" disabled={busy} onClick={() => void go()}>
          {t('know.update')}
        </Button>
        <Typography variant="caption" color="text.secondary">
          {t('know.update.help')}
        </Typography>
      </Stack>
      {busy && <LinearProgress />}
      {note && <Alert severity={note.error ? 'error' : 'success'}>{note.text}</Alert>}
    </Stack>
  )
}

/** What can be done to one store (make knowledge, edit, roles): its data is fetched only when it is opened, because it holds every employee. */
const StoreWork = ({ app, id }: { app: string; id: string }) => {
  const { data, error, reload } = useLoad<StoreList>('knowledge.storeList', { app, store: id })
  const flow = useLoad<FlowOptions>('knowledge.flowOptions')
  const runs = useLoad<{ runs: Run[] }>('knowledge.flowList', { app })
  const store = data?.stores.find((x) => x.id === id)
  if (error || flow.error) return <Alert severity="error">{error || flow.error}</Alert>
  if (!data || !flow.data || !store) return <LoadingState />
  const all = async () => {
    await reload()
    await runs.reload()
    await flow.reload()
  }
  return (
    <StoreCard
      store={store}
      roles={data.roles}
      employees={data.employees.filter((e) => e.app === store.app)}
      apps={flow.data.divisions.map((d) => d.app).filter((a, i, l) => l.indexOf(a) === i)}
      runs={(runs.data?.runs ?? []).filter((r) => r.store === id)}
      onDone={all}
    />
  )
}

/** Make or update the knowledge of the stores listed above: one line per store, opened on demand. */
const StoreActions = ({ app, only }: { app: string; only: string[] }) => {
  const t = useT()
  const { data: h } = useHealth(app, only)
  const [open, setOpen] = useState('')
  const [projects, setProjects] = useState(false)
  if (!app) return null
  return (
    <Stack spacing={0.5} sx={{ py: 1 }}>
      <Typography variant="subtitle2">{t('know.actions')}</Typography>
      {(h?.stores ?? []).map((s) => (
        <Box key={s.id}>
          <Button size="small" onClick={() => setOpen(open === s.id ? '' : s.id)}>
            {`${open === s.id ? '▾' : '▸'} ${s.title}`}
          </Button>
          <Collapse in={open === s.id} unmountOnExit>
            <StoreWork app={app} id={s.id} />
          </Collapse>
        </Box>
      ))}
      <Box>
        <Button size="small" onClick={() => setProjects(!projects)}>
          {`${projects ? '▾' : '▸'} ${t('know.stores.project')}`}
        </Button>
        <Collapse in={projects} unmountOnExit>
          <ProjectsWork app={app} />
        </Collapse>
      </Box>
    </Stack>
  )
}

/** Refresh a store from a Yojana project. */
const ProjectsWork = ({ app }: { app: string }) => {
  const { data, reload } = useStores(app)
  const flow = useLoad<FlowOptions>('knowledge.flowOptions')
  if (!flow.data || !data) return <LoadingState />
  return (
    <ProjectStores
      projects={flow.data.projects.filter((x) => x.app === app)}
      onDone={async () => {
        await reload()
      }}
    />
  )
}

/** How many stores, from the report every tab shares. */
const StoreCount = ({ app, only }: { app: string; only: string[] }) => {
  const t = useT()
  const { data } = useHealth(app, only)
  return <Chip color="info" label={`${data?.stores.length ?? '…'} ${t('know.stores')}`} />
}

export const KnowledgeWorkspace = ({
  app: fixed,
  stores: only = [],
  send: sender,
  tabs: extra = [],
  hide = [],
  replace = {},
  storeExtras,
  storesBar,
  texts,
  look
}: KnowledgeProps) => {
  const send = useTransport(sender)
  const t = useT()
  const shown = BUILT_IN.filter(([id]) => !hide.includes(id))
  const [tab, setTab] = useState<string>(shown[0]?.[0] ?? extra[0]?.id ?? 'health')
  const [pick, setPick] = useState('')
  const flow = useLoad<FlowOptions>('knowledge.flowOptions', undefined, !fixed) // the list of companies is only needed to pick one
  const apps = [...new Set((flow.data?.divisions ?? []).map((d) => d.app))]
  const app = fixed ?? (pick || (apps.length === 1 ? apps[0] : ''))
  const ctx: KnowledgeContext = { app, stores: only, send }
  const standard: Record<KnowledgeTab, ReactNode> = {
    health: <HealthView app={app} only={only} onOpen={() => setTab('stores')} />,
    map: <NetworkView app={app} only={only} />,
    data: <DataBrowser app={app} only={only} />,
    layers: (
      <>
        {storesBar ? storesBar(ctx) : <UpdateBar app={app} />}
        <KnowledgeLayers app={app} />
      </>
    ),
    knowledge: <KnowledgeGraph app={app} />,
    memory: <MemoryBrowser app={app} only={only} />,
    browse: <Graph roots={['company']} />,
    stores: (
      <>
        {storesBar ? storesBar(ctx) : <UpdateBar app={app} />}
        <StoreStatus app={app} only={only} />
        <StoreActions app={app} only={only} />
      </>
    ),
    manage: <ManageTab app={app} />,
    people: <People app={app} />,
    chat: <Chat app={app} />
  }
  const own = extra.find((x) => x.id === tab)
  const swap = replace[tab as KnowledgeTab]
  return (
    <LookCtx.Provider value={look ?? {}}>
      <TextCtx.Provider value={{ ...K, ...texts }}>
        <ExtraCtx.Provider value={storeExtras ? (store) => storeExtras(store, ctx) : undefined}>
          <HealthProvider app={app} only={only}>
            <DetailProvider app={app} only={only}>
              <Stack sx={{ px: 2 }}>
                <Stack direction="row" spacing={1} alignItems="center" sx={{ pt: 1 }}>
                  <StoreCount app={app} only={only} />
                  <Button size="small" onClick={() => refreshKnowledge()}>
                    {t('know.refresh')}
                  </Button>
                  {!fixed && (
                    <Autocomplete
                      size="small"
                      sx={{ width: 260 }}
                      options={apps}
                      value={app || null}
                      onChange={(_, v) => setPick(v ?? '')}
                      renderInput={(p) => <TextField {...p} label={t('know.company')} />}
                    />
                  )}
                </Stack>
                <Tabs value={tab} onChange={(_, v: string) => setTab(v)} variant="scrollable">
                  {shown.map(([id, label]) => (
                    <Tab key={id} value={id} label={t(label)} />
                  ))}
                  {extra.map((x) => (
                    <Tab key={x.id} value={x.id} label={x.label} />
                  ))}
                </Tabs>
                {own
                  ? own.render(ctx)
                  : swap
                    ? swap({ ...ctx, standard: standard[tab as KnowledgeTab] })
                    : standard[tab as KnowledgeTab]}
              </Stack>
            </DetailProvider>
          </HealthProvider>
        </ExtraCtx.Provider>
      </TextCtx.Provider>
    </LookCtx.Provider>
  )
}
