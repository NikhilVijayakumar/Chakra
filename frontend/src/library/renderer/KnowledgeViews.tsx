// The pictures of a company's knowledge, drawn from `knowledge.health`: how healthy each level is, the network of stores, documents, people and memory with its broken links, every data
// document with how much knowledge uses it, and each employee's memory. Nothing here changes data.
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
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TableSortLabel,
  TextField,
  Tab,
  Tabs,
  Tooltip,
  Typography
} from '@mui/material'
import { LoadingState } from '@nikhilvijayakumar/prati'
import { createContext, useContext, useMemo, useState, type ReactNode } from 'react'
import { JudgedView, type Analysis, type Audit } from './KnowledgeRun'
import { useLoad, useLook, useT } from './knowledgeKit'

interface Issue {
  kind: string
  text: string
}
export interface HealthStore {
  id: string
  title: string
  group: string
  color: string
  suite: string
  unchecked: number
  level: string
  owners: string[]
  archived: boolean
  status: string
  issues: Issue[]
  counts: { data: number; common: number; private: number; individual: number }
  needs: number
  uncovered: string[]
  reads: number
  dataAge: number | null
  knowledgeAge: number | null
  ai?: Analysis | null
  audit?: Audit | null
  roleAudits: Record<string, Audit>
  memberRoles: string[]
}
export interface ShortTerm {
  path: string
  title: string
  store: string
  exists: boolean
}
export interface HealthPerson {
  id: string
  name: string
  division: string
  app: string
  color: string
  suite: string
  divisionLook: { color: string; shape: string }
  role: string
  status: string
  issues: Issue[]
  own: number
  memory: boolean
  recent: number
  memoryDoc: { title: string; age: number | null; chars: number; excerpt: string } | null
  shortTerm: ShortTerm[]
  ownDocs: { title: string; store: string; age: number | null }[]
}
/** Where a document belongs, written in its own header: its app (colour), bundle (symbol) and division (border). */
export interface DocLook {
  app?: string
  suite?: string
  color?: string
  division?: string
  divisionColor?: string
  divisionShape?: string
}
export interface NetNode {
  id: string
  store: string
  owner?: string
  look?: DocLook
  keeper?: string
  checked?: string
  tier?: string
  kind: string
  title: string
  status: string
  reads: number
  chars: number
  age: number | null
  excerpt: string
  reasons: string[]
  archived?: boolean
}
export interface NetEdge {
  from: string
  to: string
  kind: string
}
interface Broken {
  kind: string
  from: string
  store: string
  text: string
}
export interface DataRow {
  id: string
  store: string
  storeTitle: string
  title: string
  chars: number
  age: number | null
  citedBy: number
  status: string
}
export interface Health {
  summary: Record<string, Record<string, number>>
  admin: { role: string; holder: string; roles: string[] }
  gaps: { scope: string; store: string; title: string; role: string; text: string }[]
  stores: HealthStore[]
  people: HealthPerson[]
  data: DataRow[]
  network: {
    nodes: NetNode[]
    edges: NetEdge[]
    broken: Broken[]
    components: number | null
    central: { title: string; links: number }[]
    note: string
  }
  limits: string[]
}

/** The status colours. An app's `look.colors` overwrite these for its window. */
export const STATUS_COLOR: Record<string, string> = {
  healthy: '#2e7d32',
  missing: '#b71c1c',
  weak: '#e53935',
  thin: '#ef6c00',
  conflicting: '#f9a825',
  stale: '#8d6e63',
  unused: '#607d8b'
}
const STATUSES = ['healthy', 'missing', 'weak', 'thin', 'conflicting', 'stale', 'unused']
const LEVELS = ['organization', 'team', 'product', 'project', 'individual']

type Loaded = ReturnType<typeof useLoad<Health>>
const HealthCtx = createContext<Loaded | null>(null)
/** One health report for the whole workspace: every tab reads it, so it is worked out once, not once per tab. */
export const HealthProvider = ({
  app,
  only,
  children
}: {
  app: string
  only: string[]
  children: ReactNode
}) => {
  const { rules, links } = useLook()
  const h = useLoad<Health>(
    'knowledge.health',
    { app, stores: only, rules, links, view: 'lite' },
    Boolean(app)
  )
  return <HealthCtx.Provider value={h}>{children}</HealthCtx.Provider>
}
export const useHealth = (app: string, only: string[]): Loaded => {
  const shared = useContext(HealthCtx)
  const { rules, links } = useLook()
  const own = useLoad<Health>(
    'knowledge.health',
    { app, stores: only, rules, links, view: 'lite' },
    !shared && Boolean(app)
  )
  return shared ?? own
}
/** The report with its people: they are some 2 MB, so they are asked for (once, then kept) only by the screens that show them. */
export const useHealthPeople = (app: string, only: string[], enabled = true): Loaded => {
  const base = useHealth(app, only)
  const ppl = useLoad<{ people: Health['people'] }>(
    'knowledge.health',
    { app, stores: only, view: 'people' },
    Boolean(app) && enabled
  )
  const data = useMemo(
    () => (base.data && ppl.data ? { ...base.data, people: ppl.data.people } : null),
    [base.data, ppl.data]
  )
  return {
    data,
    error: base.error || ppl.error,
    reload: async () => {
      await base.reload()
      await ppl.reload()
    }
  }
}
/** The status colours of this window: Chakra's, with the app's `look.colors` over them. */
export const useColors = (): Record<string, string> => {
  const { colors } = useLook()
  return useMemo(() => ({ ...STATUS_COLOR, ...colors }), [colors])
}
/** The link styles of this window: Chakra's, with the app's `look.edges` over them (an app's own kinds are added). */
const useEdges = () => {
  const { edges } = useLook()
  return useMemo(() => ({ ...EDGE, ...edges }), [edges])
}

const Dot = ({ status }: { status: string }) => {
  const col = useColors()
  return (
    <Box
      component="span"
      sx={{
        display: 'inline-block',
        width: 10,
        height: 10,
        borderRadius: '50%',
        bgcolor: col[status] ?? '#999',
        mr: 0.75
      }}
    />
  )
}

export const StatusChip = ({ status }: { status: string }) => {
  const col = useColors()
  const t = useT()
  return (
    <Chip
      size="small"
      sx={{ bgcolor: col[status], color: '#fff' }}
      label={t(`know.health.${status}`)}
    />
  )
}

const Legend = () => {
  const t = useT()
  return (
    <Stack direction="row" spacing={1.5} flexWrap="wrap" useFlexGap>
      {STATUSES.map((s) => (
        <Typography key={s} variant="caption">
          <Dot status={s} />
          {t(`know.health.${s}`)}
        </Typography>
      ))}
    </Stack>
  )
}

const IssueList = ({ issues }: { issues: Issue[] }) => (
  <Stack spacing={0.25}>
    {issues.map((i, n) => (
      <Typography key={n} variant="caption" color="text.secondary">
        {`${i.kind}: ${i.text}`}
      </Typography>
    ))}
  </Stack>
)

/** One bar split by status: how a level's stores (or people) divide between healthy and each kind of trouble. */
const StatusBar = ({ counts }: { counts: Record<string, number> }) => {
  const col = useColors()
  const t = useT()
  const total = counts.total || 1
  return (
    <Box
      sx={{
        display: 'flex',
        height: 18,
        borderRadius: 1,
        overflow: 'hidden',
        bgcolor: 'action.hover',
        width: '100%'
      }}
    >
      {STATUSES.filter((k) => counts[k]).map((k) => (
        <Tooltip key={k} title={`${counts[k]} ${t(`know.health.${k}`)}`}>
          <Box
            sx={{
              width: `${(counts[k] / total) * 100}%`,
              bgcolor: col[k],
              color: '#fff',
              fontSize: 11,
              textAlign: 'center',
              lineHeight: '18px'
            }}
          >
            {counts[k]}
          </Box>
        </Tooltip>
      ))}
    </Box>
  )
}

/** How much of what a store says it needs the data covers, and how old the data and the knowledge made from it are. */
const Coverage = ({ s }: { s: HealthStore }) => {
  const col = useColors()
  const t = useT()
  const covered = s.needs ? ((s.needs - s.uncovered.length) / s.needs) * 100 : 0
  const bar = (days: number | null, label: string) => (
    <Tooltip title={days === null ? t('know.health.none') : `${days} ${t('know.health.daysOld')}`}>
      <Box>
        <Typography
          variant="caption"
          color="text.secondary"
        >{`${label}: ${days === null ? '—' : `${days}d`}`}</Typography>
        <Box sx={{ height: 6, bgcolor: 'action.hover', borderRadius: 1 }}>
          <Box
            sx={{
              height: 6,
              width: `${Math.min(100, ((days ?? 0) / 365) * 100)}%`,
              bgcolor: (days ?? 0) > 180 ? col.stale : col.healthy,
              borderRadius: 1
            }}
          />
        </Box>
      </Box>
    </Tooltip>
  )
  return (
    <Stack direction="row" spacing={2} sx={{ py: 0.5 }}>
      <Box sx={{ flex: 1 }}>
        <Typography
          variant="caption"
          color="text.secondary"
        >{`${t('know.health.coverage')}: ${s.needs - s.uncovered.length}/${s.needs}`}</Typography>
        <LinearProgress
          variant="determinate"
          value={covered}
          color={covered >= 50 ? 'success' : 'warning'}
        />
      </Box>
      <Box sx={{ flex: 1 }}>{bar(s.dataAge, t('know.health.dataAge'))}</Box>
      <Box sx={{ flex: 1 }}>{bar(s.knowledgeAge, t('know.health.knowledgeAge'))}</Box>
    </Stack>
  )
}

const BROKEN_LABEL: Record<string, string> = {
  'cites-missing': 'know.broken.cites',
  'read-missing': 'know.broken.read',
  'data-unused': 'know.broken.dataUnused',
  'no-source': 'know.broken.noSource'
}

/** What is wrong with the links: knowledge that names data that is not there, memory that points at nothing, data nothing uses, knowledge that names no source. */
const BrokenList = ({ items }: { items: Broken[] }) => {
  const t = useT()
  const [open, setOpen] = useState('')
  const kinds = Object.keys(BROKEN_LABEL).filter((k) => items.some((i) => i.kind === k))
  if (items.length === 0) return <Alert severity="success">{t('know.broken.none')}</Alert>
  return (
    <Stack spacing={0.5}>
      <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
        {kinds.map((k) => (
          <Chip
            key={k}
            color={open === k ? 'primary' : 'default'}
            onClick={() => setOpen(open === k ? '' : k)}
            label={`${items.filter((i) => i.kind === k).length} ${t(BROKEN_LABEL[k])}`}
          />
        ))}
      </Stack>
      {kinds.map((k) => (
        <Collapse key={k} in={open === k} unmountOnExit>
          {items
            .filter((i) => i.kind === k)
            .map((i, n) => (
              <Typography key={n} variant="body2">{`• ${i.text}`}</Typography>
            ))}
        </Collapse>
      ))}
    </Stack>
  )
}

/** How good the company's knowledge is, level by level, drawn as bars; then each store with its coverage and freshness; then the broken links. */
export const HealthView = ({
  app,
  only,
  onOpen
}: {
  app: string
  only: string[]
  onOpen: (store: string) => void
}) => {
  const t = useT()
  const { data, error, reload } = useHealthPeople(app, only)
  const [level, setLevel] = useState('')
  const [mode, setMode] = useState<'measured' | 'judged'>('measured')
  if (!app) return <Alert severity="info">{t('know.company.pick')}</Alert>
  if (error) return <Alert severity="error">{error}</Alert>
  if (!data) return <LoadingState />
  const shown = level === 'individual' ? [] : data.stores.filter((s) => !level || s.level === level)
  return (
    <Stack spacing={1.5} sx={{ py: 1 }}>
      <Tabs value={mode} onChange={(_, v: 'measured' | 'judged') => setMode(v)}>
        <Tab value="measured" label={t('know.health.measured')} />
        <Tab value="judged" label={t('know.health.judged')} />
      </Tabs>
      {mode === 'judged' && <JudgedView admin={data.admin} stores={data.stores} onDone={reload} />}
      {mode === 'measured' && (
        <>
          <Typography variant="body2" color="text.secondary">
            {t('know.health.note')}
          </Typography>
          <Legend />
          <Stack spacing={0.75}>
            {LEVELS.map((lv) => {
              const s = data.summary[lv]
              if (!s || !s.total) return null
              return (
                <Stack
                  key={lv}
                  direction="row"
                  spacing={1}
                  alignItems="center"
                  sx={{ cursor: 'pointer', opacity: level && level !== lv ? 0.5 : 1 }}
                  onClick={() => setLevel(level === lv ? '' : lv)}
                >
                  <Typography
                    variant="body2"
                    sx={{ width: 120 }}
                  >{`${t(`know.level.${lv}`)} · ${s.total}`}</Typography>
                  <StatusBar counts={s} />
                </Stack>
              )
            })}
          </Stack>
          {shown.map((s) => (
            <Card key={s.id} variant="outlined">
              <CardContent sx={{ py: 1 }}>
                <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
                  <Typography variant="subtitle1" sx={{ minWidth: 160 }}>
                    {s.title}
                  </Typography>
                  <StatusChip status={s.status} />
                  <Chip size="small" variant="outlined" label={t(`know.level.${s.level}`)} />
                  <Chip
                    size="small"
                    variant="outlined"
                    label={`${s.counts.data} ${t('know.data.docs')}`}
                  />
                  <Chip
                    size="small"
                    variant="outlined"
                    label={`${s.counts.common + s.counts.private} ${t('know.health.knowledge')}`}
                  />
                  <Chip
                    size="small"
                    variant="outlined"
                    label={`${s.counts.individual} ${t('know.health.individual')}`}
                  />
                  <Chip
                    size="small"
                    variant="outlined"
                    label={`${s.reads} ${t('know.health.reads')}`}
                  />
                  {s.archived && <Chip size="small" label={t('know.stores.archived')} />}
                  <Box sx={{ flex: 1 }} />
                  <Button size="small" onClick={() => onOpen(s.id)}>
                    {t('know.health.improve')}
                  </Button>
                </Stack>
                <Typography
                  variant="caption"
                  color="text.secondary"
                >{`${t('know.stores.owners')}: ${s.owners.join(', ') || '—'}`}</Typography>
                <Coverage s={s} />
                <IssueList issues={s.issues} />
              </CardContent>
            </Card>
          ))}
          {data.gaps.length > 0 && (
            <Box>
              <Typography variant="overline">{t('know.health.gaps')}</Typography>
              {data.gaps.map((g, i) => (
                <Typography
                  key={i}
                  variant="body2"
                  color="error"
                >{`• ${g.title}: ${g.text}`}</Typography>
              ))}
            </Box>
          )}
          {(!level || level === 'individual') &&
            [...new Set(data.people.map((p) => p.division))].sort().map((division) => {
              const list = data.people.filter((p) => p.division === division)
              const bad = list.filter((p) => p.status !== 'healthy').length
              return (
                <Box key={division}>
                  <Typography variant="overline">{`${t('know.level.individual')} · ${division} · ${list.length}${bad ? ` · ${bad} ${t('know.health.needAttention')}` : ''}`}</Typography>
                  {list.map((p) => (
                    <Stack
                      key={p.id}
                      direction="row"
                      spacing={1}
                      alignItems="flex-start"
                      sx={{ py: 0.5 }}
                    >
                      <Typography
                        variant="body2"
                        sx={{ minWidth: 220 }}
                      >{`${p.name} · ${p.role}`}</Typography>
                      <StatusChip status={p.status} />
                      <IssueList issues={p.issues} />
                    </Stack>
                  ))}
                </Box>
              )
            })}
          <Box>
            <Typography variant="overline">{t('know.health.broken')}</Typography>
            <BrokenList items={data.network.broken} />
          </Box>
          <Box>
            <Typography variant="overline">{t('know.health.limits')}</Typography>
            {data.limits.map((l) => (
              <Typography
                key={l}
                variant="caption"
                display="block"
                color="text.secondary"
              >{`• ${l}`}</Typography>
            ))}
          </Box>
        </>
      )}
    </Stack>
  )
}

// ---- the network

export const EDGE: Record<
  string,
  { color: string; dash?: string; width?: number; label?: string }
> = {
  extra: { color: '#00897b', width: 1.4, label: 'know.edge.extra' },
  in: { color: '#cfd8dc', width: 0.8, label: 'know.edge.in' },
  cites: { color: '#1976d2', width: 1.6, label: 'know.edge.cites' },
  mentions: { color: '#90a4ae', dash: '4 3', width: 1.2, label: 'know.edge.mentions' },
  wrote: { color: '#8e24aa', width: 1.2, label: 'know.edge.wrote' },
  read: { color: '#43a047', width: 1.2, label: 'know.edge.read' },
  broken: { color: '#d32f2f', dash: '3 3', width: 1.8, label: 'know.edge.broken' }
}
const SIZE = 1000

interface Placed extends NetNode {
  x: number
  y: number
  r: number
}

/** Put every node somewhere: stores on a ring, each store's documents in a ring round it, people on an outer ring. Fixed rules, so the picture is the same every time. */
const place = (nodes: NetNode[]): Placed[] => {
  const stores = nodes.filter((n) => n.kind === 'store')
  const people = nodes.filter((n) => n.kind === 'person')
  const cx = SIZE / 2
  const ring = stores.length <= 1 ? 0 : 250 + Math.max(0, stores.length - 6) * 25
  const at = new Map<string, { x: number; y: number }>()
  const out: Placed[] = []
  stores.forEach((s, i) => {
    const a = (2 * Math.PI * i) / Math.max(stores.length, 1) - Math.PI / 2
    const p = { x: cx + ring * Math.cos(a), y: cx + ring * Math.sin(a) }
    at.set(s.id, p)
    out.push({ ...s, ...p, r: 22 })
    const docs = nodes.filter((n) => n.store === s.id && n.kind !== 'store' && n.kind !== 'person')
    const radius = Math.min(150, 48 + docs.length * 4)
    docs.forEach((d, j) => {
      const b = (2 * Math.PI * j) / docs.length + a
      out.push({
        ...d,
        x: p.x + radius * Math.cos(b),
        y: p.y + radius * Math.sin(b),
        r: d.kind === 'memory' ? 8 : 7 + Math.min(5, Math.sqrt(d.reads))
      })
    })
  })
  const outer = ring + 230
  people.forEach((n, i) => {
    const a = (2 * Math.PI * i) / Math.max(people.length, 1)
    out.push({
      ...n,
      x: cx + Math.min(outer, 460) * Math.cos(a),
      y: cx + Math.min(outer, 460) * Math.sin(a),
      r: 9
    })
  })
  return out
}

export type NodeShape =
  'circle' | 'square' | 'diamond' | 'triangle' | 'ring' | 'cross' | 'hexagon' | 'star'
const SHAPES: Record<string, NodeShape> = {
  store: 'circle',
  data: 'square',
  own: 'diamond',
  memory: 'triangle',
  person: 'ring',
  missing: 'cross'
}

/** The outline of a shape at (x, y) with radius r, drawn in the status colour. */
const Figure = ({
  shape,
  x,
  y,
  r,
  fill,
  picked,
  onPick
}: {
  shape: NodeShape
  x: number
  y: number
  r: number
  fill: string
  picked: boolean
  onPick: () => void
}) => {
  const common = {
    fill,
    stroke: picked ? '#000' : '#fff',
    strokeWidth: picked ? 3 : 1.5,
    onClick: onPick,
    style: { cursor: 'pointer' }
  }
  const ring = (k: number): string =>
    Array.from(
      { length: k },
      (_, i) =>
        `${x + r * Math.cos((2 * Math.PI * i) / k - Math.PI / 2)},${y + r * Math.sin((2 * Math.PI * i) / k - Math.PI / 2)}`
    ).join(' ')
  if (shape === 'square')
    return <rect x={x - r} y={y - r} width={r * 2} height={r * 2} {...common} />
  if (shape === 'diamond')
    return (
      <polygon
        points={`${x},${y - r * 1.3} ${x + r * 1.3},${y} ${x},${y + r * 1.3} ${x - r * 1.3},${y}`}
        {...common}
      />
    )
  if (shape === 'triangle')
    return (
      <polygon
        points={`${x},${y - r - 2} ${x + r + 2},${y + r} ${x - r - 2},${y + r}`}
        {...common}
      />
    )
  if (shape === 'hexagon') return <polygon points={ring(6)} {...common} />
  if (shape === 'star')
    return (
      <polygon
        points={Array.from(
          { length: 10 },
          (_, i) =>
            `${x + (i % 2 ? r * 0.45 : r * 1.2) * Math.cos((Math.PI * i) / 5 - Math.PI / 2)},${y + (i % 2 ? r * 0.45 : r * 1.2) * Math.sin((Math.PI * i) / 5 - Math.PI / 2)}`
        ).join(' ')}
        {...common}
      />
    )
  if (shape === 'ring')
    return (
      <circle
        cx={x}
        cy={y}
        r={r}
        {...common}
        fill="#fff"
        stroke={fill}
        strokeWidth={picked ? 4 : 3}
      />
    )
  if (shape === 'cross')
    return (
      <g onClick={onPick} style={{ cursor: 'pointer' }}>
        <circle cx={x} cy={y} r={9} fill="#fff" stroke={fill} strokeWidth={2} />
        <path
          d={`M${x - 4} ${y - 4}L${x + 4} ${y + 4}M${x + 4} ${y - 4}L${x - 4} ${y + 4}`}
          stroke={fill}
          strokeWidth={2}
        />
      </g>
    )
  return <circle cx={x} cy={y} r={r} {...common} />
}

const Shape = ({ n, picked, onPick }: { n: Placed; picked: boolean; onPick: () => void }) => {
  const col = useColors()
  const look = useLook()
  const fill = col[n.status] ?? '#999'
  const shape = look.shapes?.[n.kind] ?? SHAPES[n.kind] ?? 'circle'
  const own = look.node?.(n, { fill, picked, shape, onPick })
  return (
    <g>
      <title>{`${n.title} (${n.kind}, ${n.status})`}</title>
      {own ?? (
        <Figure shape={shape} x={n.x} y={n.y} r={n.r} fill={fill} picked={picked} onPick={onPick} />
      )}
      {(n.kind === 'store' || n.kind === 'person') && (
        <text x={n.x} y={n.y + n.r + 13} fontSize={11} textAnchor="middle" fill="currentColor">
          {n.title.length > 22 ? `${n.title.slice(0, 21)}…` : n.title}
        </text>
      )}
    </g>
  )
}

/** The knowledge map: every store, document, memory and person of the company as a node coloured by status, with the links between them. Click a node to read why. */
export const NetworkView = ({ app, only }: { app: string; only: string[] }) => {
  const edgeStyles = useEdges()
  const t = useT()
  const { data, error } = useHealth(app, only)
  const [picked, setPicked] = useState('')
  const [zoom, setZoom] = useState(1)
  const [off, setOff] = useState<string[]>(['in'])
  const [kinds, setKinds] = useState<string[]>([])
  const look = useLook()
  const size = look.size ?? SIZE
  const nodes = useMemo(() => {
    const shown = (data?.network.nodes ?? []).filter(
      (n) => kinds.length === 0 || kinds.includes(n.kind) || n.kind === 'store'
    )
    const put = place(shown)
    if (!look.layout) return put
    const own = look.layout(shown, data?.network.edges ?? [], size)
    return put.map((n) => (own[n.id] ? { ...n, ...own[n.id] } : n))
  }, [data, kinds, look, size])
  if (!app) return <Alert severity="info">{t('know.company.pick')}</Alert>
  if (error) return <Alert severity="error">{error}</Alert>
  if (!data) return <LoadingState />
  const byId = new Map(nodes.map((n) => [n.id, n]))
  const all = [
    ...data.network.edges,
    ...(look.deriveLinks?.(data.network.nodes, data.network.edges) ?? [])
  ]
  const edges = all.filter((e) => !off.includes(e.kind) && byId.has(e.from) && byId.has(e.to))
  const sel = byId.get(picked)
  const links = all.filter((e) => e.from === picked || e.to === picked)
  const label = (id: string): string => byId.get(id)?.title ?? id
  const toggle = (list: string[], v: string, set: (x: string[]) => void) =>
    set(list.includes(v) ? list.filter((x) => x !== v) : [...list, v])
  return (
    <Stack spacing={1} sx={{ py: 1 }}>
      <Typography variant="body2" color="text.secondary">
        {t('know.map.note')}
      </Typography>
      <Legend />
      <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap alignItems="center">
        {Object.entries(edgeStyles).map(([k, e]) => (
          <Chip
            key={k}
            size="small"
            variant={off.includes(k) ? 'outlined' : 'filled'}
            onClick={() => toggle(off, k, setOff)}
            label={
              <span>
                <span
                  style={{
                    display: 'inline-block',
                    width: 18,
                    borderTop: `3px ${e.dash ? 'dashed' : 'solid'} ${e.color}`,
                    verticalAlign: 'middle',
                    marginRight: 6
                  }}
                />
                {t(e.label ?? k)}
              </span>
            }
          />
        ))}
        <Box sx={{ flex: 1 }} />
        <Autocomplete
          multiple
          size="small"
          sx={{ minWidth: 260 }}
          options={['data', 'common', 'private', 'own', 'memory', 'person', 'missing']}
          value={kinds}
          onChange={(_, v) => setKinds(v)}
          getOptionLabel={(k) => t(`know.kind.${k}`)}
          renderInput={(p) => (
            <TextField {...p} label={t('know.map.show')} placeholder={t('know.map.all')} />
          )}
        />
        <Button size="small" onClick={() => setZoom(Math.max(0.5, zoom - 0.25))}>
          {'−'}
        </Button>
        <Typography variant="caption">{`${Math.round(zoom * 100)}%`}</Typography>
        <Button size="small" onClick={() => setZoom(Math.min(3, zoom + 0.25))}>
          {'+'}
        </Button>
      </Stack>
      <Stack direction={{ xs: 'column', lg: 'row' }} spacing={1}>
        <Box
          sx={{
            flex: 1,
            overflow: 'auto',
            maxHeight: 640,
            border: 1,
            borderColor: 'divider',
            borderRadius: 1
          }}
        >
          <svg
            width={size * zoom}
            height={size * zoom}
            viewBox={`0 0 ${size} ${size}`}
            style={{ display: 'block', minWidth: 600 }}
            onClick={() => setPicked('')}
          >
            {edges.map((e, i) => {
              const a = byId.get(e.from)!
              const b = byId.get(e.to)!
              const s = edgeStyles[e.kind] ?? edgeStyles.extra
              return (
                <line
                  key={i}
                  x1={a.x}
                  y1={a.y}
                  x2={b.x}
                  y2={b.y}
                  stroke={s.color}
                  strokeWidth={s.width ?? 1.2}
                  strokeDasharray={s.dash}
                  opacity={picked && e.from !== picked && e.to !== picked ? 0.15 : 0.9}
                />
              )
            })}
            {nodes.map((n) => (
              <g
                key={n.id}
                opacity={
                  picked && n.id !== picked && !links.some((e) => e.from === n.id || e.to === n.id)
                    ? 0.3
                    : n.archived
                      ? 0.45
                      : 1
                }
                onClick={(ev) => ev.stopPropagation()}
              >
                <Shape n={n} picked={n.id === picked} onPick={() => setPicked(n.id)} />
              </g>
            ))}
          </svg>
        </Box>
        <Card variant="outlined" sx={{ width: { lg: 340 }, flexShrink: 0 }}>
          <CardContent>
            {!sel ? (
              <Stack spacing={0.5}>
                <Typography variant="subtitle2">{t('know.map.pick')}</Typography>
                <Typography
                  variant="caption"
                  color="text.secondary"
                >{`${nodes.length} ${t('know.health.documents')}, ${edges.length} ${t('know.health.edges')}${data.network.components === null ? '' : `, ${data.network.components} ${t('know.health.islands')}`}`}</Typography>
                {data.network.central.length > 0 && (
                  <Typography
                    variant="caption"
                    color="text.secondary"
                  >{`${t('know.health.central')}: ${data.network.central.map((c) => `${c.title} (${c.links})`).join(' · ')}`}</Typography>
                )}
                {data.network.note && (
                  <Typography variant="caption" color="text.secondary">
                    {data.network.note}
                  </Typography>
                )}
              </Stack>
            ) : (
              <Stack spacing={0.75}>
                <Typography variant="subtitle1">{sel.title}</Typography>
                <Stack direction="row" spacing={1}>
                  <Chip size="small" variant="outlined" label={t(`know.kind.${sel.kind}`)} />
                  <StatusChip status={sel.status} />
                </Stack>
                <Typography variant="caption" color="text.secondary">
                  {[
                    sel.store && label(sel.store) !== sel.title ? label(sel.store) : '',
                    sel.age === null ? '' : `${sel.age}d`,
                    sel.chars ? `${sel.chars} ${t('know.map.chars')}` : '',
                    sel.reads ? `${sel.reads} ${t('know.health.reads')}` : ''
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </Typography>
                {sel.reasons.map((r, i) => (
                  <Typography
                    key={i}
                    variant="caption"
                    color="text.secondary"
                  >{`• ${r}`}</Typography>
                ))}
                {sel.excerpt && (
                  <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>
                    {sel.excerpt}
                  </Typography>
                )}
                {links.length > 0 && (
                  <Typography variant="overline">{t('know.map.links')}</Typography>
                )}
                {links.map((e, i) => {
                  const other = e.from === picked ? e.to : e.from
                  return (
                    <Typography
                      key={i}
                      variant="caption"
                      sx={{ cursor: 'pointer' }}
                      onClick={() => byId.has(other) && setPicked(other)}
                    >
                      {`${t((edgeStyles[e.kind] ?? edgeStyles.extra).label ?? e.kind)}${e.from === picked ? ' →' : ' ←'} ${label(other)}`}
                    </Typography>
                  )
                })}
              </Stack>
            )}
          </CardContent>
        </Card>
      </Stack>
    </Stack>
  )
}

// ---- data

type SortKey = 'storeTitle' | 'title' | 'chars' | 'age' | 'citedBy' | 'status'

/** Every data document of the company: where it is, how big and how old, and how many pieces of knowledge cite it. Data nobody cites is flagged. */
export const DataView = ({ app, only }: { app: string; only: string[] }) => {
  const t = useT()
  const { data, error } = useHealth(app, only)
  const [find, setFind] = useState('')
  const [store, setStore] = useState<string | null>(null)
  const [by, setBy] = useState<SortKey>('storeTitle')
  const [desc, setDesc] = useState(false)
  const rows = useMemo(() => {
    const keep = (data?.data ?? []).filter(
      (r) =>
        (!store || r.storeTitle === store) &&
        (!find || r.title.toLowerCase().includes(find.toLowerCase()))
    )
    return [...keep].sort((a, b) => {
      const x = a[by] ?? -1
      const y = b[by] ?? -1
      return (x < y ? -1 : x > y ? 1 : 0) * (desc ? -1 : 1)
    })
  }, [data, find, store, by, desc])
  if (!app) return <Alert severity="info">{t('know.company.pick')}</Alert>
  if (error) return <Alert severity="error">{error}</Alert>
  if (!data) return <LoadingState />
  const total = rows.reduce((n, r) => n + r.chars, 0)
  const max = Math.max(1, ...rows.map((r) => r.chars))
  const head = (k: SortKey, label: string, right = false): ReactNode => (
    <TableCell align={right ? 'right' : 'left'}>
      <TableSortLabel
        active={by === k}
        direction={desc ? 'desc' : 'asc'}
        onClick={() => {
          setDesc(by === k ? !desc : false)
          setBy(k)
        }}
      >
        {label}
      </TableSortLabel>
    </TableCell>
  )
  return (
    <Stack spacing={1} sx={{ py: 1 }}>
      <Typography variant="body2" color="text.secondary">
        {t('know.data.note')}
      </Typography>
      <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
        <TextField
          size="small"
          label={t('know.data.find')}
          value={find}
          onChange={(e) => setFind(e.target.value)}
        />
        <Autocomplete
          size="small"
          sx={{ width: 240 }}
          options={[...new Set(data.data.map((r) => r.storeTitle))]}
          value={store}
          onChange={(_, v) => setStore(v)}
          renderInput={(p) => <TextField {...p} label={t('know.data.store')} />}
        />
        <Chip label={`${rows.length} ${t('know.data.docs')}`} />
        <Chip label={`${total.toLocaleString()} ${t('know.map.chars')}`} />
        <Chip
          color={rows.some((r) => r.citedBy === 0) ? 'warning' : 'success'}
          label={`${rows.filter((r) => r.citedBy === 0).length} ${t('know.data.uncited')}`}
        />
      </Stack>
      <Table size="small">
        <TableHead>
          <TableRow>
            {head('storeTitle', t('know.data.store'))}
            {head('title', t('know.data.title'))}
            {head('chars', t('know.data.size'), true)}
            {head('age', t('know.data.age'), true)}
            {head('citedBy', t('know.data.citedBy'), true)}
            {head('status', t('know.data.status'))}
          </TableRow>
        </TableHead>
        <TableBody>
          {rows.map((r) => (
            <TableRow key={r.id} hover>
              <TableCell>{r.storeTitle}</TableCell>
              <TableCell>{r.title}</TableCell>
              <TableCell align="right" sx={{ minWidth: 140 }}>
                <Box sx={{ position: 'relative' }}>
                  <Box
                    sx={{
                      position: 'absolute',
                      inset: 0,
                      width: `${(r.chars / max) * 100}%`,
                      bgcolor: 'action.hover'
                    }}
                  />
                  <Box sx={{ position: 'relative' }}>{r.chars.toLocaleString()}</Box>
                </Box>
              </TableCell>
              <TableCell align="right">{r.age === null ? '—' : `${r.age}d`}</TableCell>
              <TableCell align="right">{r.citedBy}</TableCell>
              <TableCell>
                <StatusChip status={r.status} />
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </Stack>
  )
}

// ---- memory

/** Each employee's memory: the short-term documents they read lately, newest first (a gone document is shown in red), what they wrote for themselves, and their memory digest. */
export const MemoryView = ({ app, only }: { app: string; only: string[] }) => {
  const col = useColors()
  const t = useT()
  const { data, error } = useHealthPeople(app, only)
  const [open, setOpen] = useState('')
  if (!app) return <Alert severity="info">{t('know.company.pick')}</Alert>
  if (error) return <Alert severity="error">{error}</Alert>
  if (!data) return <LoadingState />
  const order = (s: string): number => STATUSES.indexOf(s)
  const people = [...data.people].sort(
    (a, b) => order(b.status) - order(a.status) || a.name.localeCompare(b.name)
  )
  return (
    <Stack spacing={1} sx={{ py: 1 }}>
      <Typography variant="body2" color="text.secondary">
        {t('know.memory.note')}
      </Typography>
      <Stack direction="row" spacing={1}>
        <Chip
          label={`${data.people.filter((p) => p.memory).length}/${data.people.length} ${t('know.memory.have')}`}
        />
        <Chip
          label={`${data.people.reduce((n, p) => n + p.recent, 0)} ${t('know.memory.reads')}`}
        />
        <Chip
          color={
            data.people.some((p) => p.shortTerm.some((s) => !s.exists)) ? 'warning' : 'default'
          }
          label={`${data.people.reduce((n, p) => n + p.shortTerm.filter((s) => !s.exists).length, 0)} ${t('know.memory.gone')}`}
        />
      </Stack>
      {people.map((p) => (
        <Card key={p.id} variant="outlined">
          <CardContent sx={{ py: 1 }}>
            <Stack
              direction="row"
              spacing={1}
              alignItems="center"
              sx={{ cursor: 'pointer' }}
              onClick={() => setOpen(open === p.id ? '' : p.id)}
            >
              <Typography
                variant="subtitle2"
                sx={{ minWidth: 220 }}
              >{`${p.name} · ${p.role}`}</Typography>
              <StatusChip status={p.status} />
              <Tooltip title={`${p.recent}/20 ${t('know.memory.slots')}`}>
                <Stack direction="row" spacing={0.25}>
                  {Array.from({ length: 20 }, (_, i) => {
                    const s = p.shortTerm[i]
                    return (
                      <Box
                        key={i}
                        sx={{
                          width: 8,
                          height: 14,
                          borderRadius: 0.5,
                          bgcolor: !s ? 'action.hover' : s.exists ? col.healthy : col.missing,
                          opacity: s ? 1 - i * 0.025 : 1
                        }}
                      />
                    )
                  })}
                </Stack>
              </Tooltip>
              <Chip
                size="small"
                variant="outlined"
                label={
                  p.memoryDoc
                    ? `${t('know.health.hasMemory')}${p.memoryDoc.age === null ? '' : ` · ${p.memoryDoc.age}d`}`
                    : t('know.health.noMemory')
                }
              />
              <Chip size="small" variant="outlined" label={`${p.own} ${t('know.health.own')}`} />
            </Stack>
            <Collapse in={open === p.id} unmountOnExit>
              <Stack spacing={0.75} sx={{ pt: 1 }}>
                <IssueList issues={p.issues} />
                {p.memoryDoc && (
                  <Box>
                    <Typography variant="overline">{t('know.memory.digest')}</Typography>
                    <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>
                      {p.memoryDoc.excerpt}
                    </Typography>
                  </Box>
                )}
                <Typography variant="overline">{t('know.memory.short')}</Typography>
                {p.shortTerm.length === 0 && (
                  <Typography variant="caption" color="text.secondary">
                    {t('know.memory.noReads')}
                  </Typography>
                )}
                {p.shortTerm.map((s, i) => (
                  <Typography
                    key={i}
                    variant="caption"
                    sx={{ color: s.exists ? 'text.primary' : col.missing }}
                  >{`${i + 1}. ${s.title}${s.store ? ` · ${s.store}` : ''}${s.exists ? '' : ` (${t('know.memory.goneNote')})`}`}</Typography>
                ))}
                {p.ownDocs.length > 0 && (
                  <Typography variant="overline">{t('know.memory.own')}</Typography>
                )}
                {p.ownDocs.map((d, i) => (
                  <Typography
                    key={i}
                    variant="caption"
                  >{`${d.title} · ${d.store}${d.age === null ? '' : ` · ${d.age}d`}`}</Typography>
                ))}
              </Stack>
            </Collapse>
          </CardContent>
        </Card>
      ))}
    </Stack>
  )
}
