// The company's knowledge as a graph of small linked documents: an index at the top that says what is below it, each branch with its own index, and every node with its connections.
// This screen lists, filters and searches them (the index answers from a database, not by reading files), opens one node with its path, its next level and its connections, draws the
// neighbourhood of a node, and analyses the whole graph. Nothing here reads a document body until one is opened.
import {
  Alert,
  Box,
  Breadcrumbs,
  Button,
  Card,
  CardActionArea,
  CardContent,
  Chip,
  LinearProgress,
  Link,
  MenuItem,
  Stack,
  Tab,
  Tabs,
  TextField,
  Tooltip,
  Typography
} from '@mui/material'
import { LoadingState, MarkdownBody } from '@nikhilvijayakumar/prati'
import { useState, type ReactNode } from 'react'
import { AuditPanel } from './KnowledgeAudit'
import { op, refreshKnowledge, useLoad, useT } from './knowledgeKit'

interface Look {
  suite?: string
  color?: string
  divisionColor?: string
  divisionShape?: string
}
interface GCard {
  id: string
  title: string
  kind: string
  level: number
  parent: string
  summary: string
  tier: string
  tags: string[]
  app: string
  division: string
  owner: string
  look: Look
  chars: number
  children?: number
  hit?: string
  hops?: number
  topic?: { id: string; label: string } | null
}
interface Detail extends Omit<GCard, 'children'> {
  body: string
  by: string
  sources: string[]
  tracking?: {
    aliases?: string[]
    evidence?: { source: string; title: string; revision: string; start: number; quote: string; taskId: string }[]
    work?: { projectId: string; storyId: string; runId: string; taskId: string; publishTaskId: string; artifact: string; version: number }
    legacy?: { projectId: string; storyId: string; runId: string; migrationTaskId: string; dispatchId: string }
  }
  path: { id: string; title: string; kind: string }[]
  children: GCard[]
  links: { rel: string; to: string; title: string; missing: boolean }[]
  linkedFrom: { rel: string; from: string; title: string }[]
}
interface Analysis {
  total: number
  links: number
  byLevel: Record<string, number>
  byKind: Record<string, number>
  byTier: Record<string, number>
  byApp: Record<string, number>
  byDivision: Record<string, number>
  hubs: { id: string; title: string; connections: number }[]
  orphans: { id: string; title: string; parent: string }[]
  unconnected: { id: string; title: string; kind: string }[]
  brokenLinks: { src: string; rel: string; dst: string }[]
  emptyIndexes: { id: string; title: string }[]
  noExplanation: { id: string; title: string }[]
  noOwner: number
  wideIndexes: { id: string; title: string; children: number }[]
  matrix: { app: string; kind: string; n: number }[]
  parts: { count: number; largest: number; sizes: number[] }
}
interface MapData {
  nodes: GCard[]
  edges: { from: string; to: string; kind: string }[]
  centre: string
}

const GREY = '#90a4ae'
const KINDS = [
  'index',
  'app',
  'division',
  'workflow',
  'step',
  'role',
  'skill',
  'task',
  'employee',
  'team',
  'product',
  'release',
  'term',
  'concept',
  'tool',
  'decision',
  'memory'
]
const TIERS: Record<string, string> = {
  short: 'Short-term: read lately',
  normal: 'Normal',
  deep: 'Deep: detail you dig down to'
}
const SUITE: Record<string, string> = { dharma: '☸', karma: '⚙', riddhi: '✦', vyasa: '✎' }
const ENTITY_LAYERS = {
  organization: { title: 'Organization and products', kinds: ['app', 'division', 'team', 'role', 'employee', 'product', 'release'] },
  delivery: { title: 'Workflows and delivery', kinds: ['workflow', 'step', 'task', 'skill', 'tool', 'decision'] },
  terminology: { title: 'Entities and terminology', kinds: ['term', 'concept', 'memory'] },
  semantic: { title: 'Semantic groups', kinds: ['term', 'concept', 'product', 'workflow', 'decision', 'memory'] }
}
type EntityLayer = keyof typeof ENTITY_LAYERS
const ENTITY_STYLE: Record<string, { color: string; shape: 'square' | 'diamond' | 'circle' }> = {
  app: { color: '#2563eb', shape: 'square' },
  product: { color: '#9333ea', shape: 'diamond' },
  release: { color: '#7c3aed', shape: 'circle' },
  division: { color: '#0891b2', shape: 'square' },
  team: { color: '#0e7490', shape: 'diamond' },
  employee: { color: '#16a34a', shape: 'circle' },
  role: { color: '#0f766e', shape: 'diamond' },
  workflow: { color: '#4f46e5', shape: 'square' },
  step: { color: '#4338ca', shape: 'circle' },
  task: { color: '#ea580c', shape: 'diamond' },
  skill: { color: '#7c3aed', shape: 'circle' },
  tool: { color: '#475569', shape: 'square' },
  decision: { color: '#15803d', shape: 'diamond' },
  term: { color: '#0284c7', shape: 'diamond' },
  concept: { color: '#b45309', shape: 'square' },
  memory: { color: '#be185d', shape: 'circle' }
}
const TOPIC_COLORS = ['#0369a1', '#a21caf', '#15803d', '#b45309', '#4338ca', '#0f766e', '#be123c', '#7c3aed']
const topicColor = (id: string) => TOPIC_COLORS[Array.from(id).reduce((hash, char) => (hash * 31 + char.charCodeAt(0)) % TOPIC_COLORS.length, 0)]

/** A node's mark: the app's colour, its tier as the shape (short-term a diamond, normal a circle, deep a square), a division as a border, an index drawn larger. */
const Glyph = ({ n, size = 16, entity = false, semantic = false }: { n: Pick<GCard, 'tier' | 'kind' | 'look' | 'topic'>; size?: number; entity?: boolean; semantic?: boolean }) => {
  const style = entity ? ENTITY_STYLE[n.kind] : undefined
  const c = semantic ? (n.topic ? topicColor(n.topic.id) : GREY) : style?.color || n.look?.color || GREY
  const shape = style?.shape ?? (n.tier === 'deep' ? 'square' : n.tier === 'short' ? 'diamond' : 'circle')
  const r = n.kind === 'index' ? 6.5 : 5
  const edge = entity ? undefined : n.look?.divisionColor
  const body =
    shape === 'square' ? (
      <rect x={-r} y={-r} width={2 * r} height={2 * r} rx={1.5} fill={c} />
    ) : shape === 'diamond' ? (
      <polygon points={`0,${-r * 1.3} ${r * 1.3},0 0,${r * 1.3} ${-r * 1.3},0`} fill={c} />
    ) : (
      <circle r={r} fill={c} />
    )
  return (
    <svg width={size} height={size} viewBox="-9 -9 18 18" style={{ flexShrink: 0 }}>
      {edge &&
        (n.look?.divisionShape === 'square' ? (
          <rect
            x={-8}
            y={-8}
            width={16}
            height={16}
            rx={2}
            fill="none"
            stroke={edge}
            strokeWidth={1.6}
          />
        ) : (
          <circle r={8} fill="none" stroke={edge} strokeWidth={1.6} />
        ))}
      {body}
    </svg>
  )
}
const Suite = ({ look }: { look?: Look }) =>
  look?.suite && SUITE[look.suite] ? (
    <Box component="span" sx={{ color: look.color || GREY, fontSize: 15, lineHeight: 1 }}>
      {SUITE[look.suite]}
    </Box>
  ) : null

const NodeRow = ({
  n,
  onOpen,
  extra,
  entity,
  semantic
}: {
  n: GCard
  onOpen: (id: string) => void
  extra?: ReactNode
  entity?: boolean
  semantic?: boolean
}) => {
  return (
    <Card variant="outlined">
      <CardActionArea onClick={() => onOpen(n.id)}>
        <CardContent sx={{ py: 1, '&:last-child': { pb: 1 } }}>
          <Stack direction="row" spacing={1} alignItems="center">
            <Suite look={n.look} />
            <Glyph n={n} entity={entity} semantic={semantic} />
            <Typography variant="subtitle2" sx={{ flex: 1 }}>
              {n.title}
            </Typography>
            <Chip size="small" label={n.kind} />
            {n.children ? (
              <Chip size="small" variant="outlined" label={`${n.children} below`} />
            ) : null}
            {extra}
          </Stack>
          {n.summary && (
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
              {n.summary}
            </Typography>
          )}
          {n.hit && (
            <Typography variant="caption" color="text.secondary">
              {`…${n.hit}`}
            </Typography>
          )}
        </CardContent>
      </CardActionArea>
    </Card>
  )
}

/** The neighbourhood of a node as a picture: the node in the middle, what is one step away on a ring, two steps on the next. Click a node to go there. */
const MapPicture = ({ data, onOpen, entity, semantic }: { data: MapData; onOpen: (id: string) => void; entity?: boolean; semantic?: boolean }) => {
  const W = 880
  const H = 560
  const centre = data.nodes.find((n) => n.id === data.centre)
  const rings = new Map<number, GCard[]>()
  for (const n of data.nodes) {
    if (n === centre) continue
    const h = n.hops ?? 1
    rings.set(h, [...(rings.get(h) ?? []), n])
  }
  const at = new Map<string, [number, number]>()
  if (centre) at.set(centre.id, [W / 2, H / 2])
  const top = !centre // no centre: the top of the graph, laid out by level
  if (top) {
    const byLevel = new Map<number, GCard[]>()
    for (const n of data.nodes) byLevel.set(n.level, [...(byLevel.get(n.level) ?? []), n])
    for (const [lv, list] of byLevel)
      list.forEach((n, i) => at.set(n.id, [((i + 1) * W) / (list.length + 1), 60 + lv * 150]))
  } else
    for (const [h, list] of rings)
      (semantic ? [...list].sort((a, b) => (a.topic?.id ?? '').localeCompare(b.topic?.id ?? '')) : list).forEach((n, i) => {
        const a = (2 * Math.PI * i) / list.length - Math.PI / 2 + h * 0.3
        at.set(n.id, [W / 2 + Math.cos(a) * 150 * h * 1.25, H / 2 + Math.sin(a) * 105 * h * 1.25])
      })
  return (
    <Box sx={{ overflow: 'auto', border: 1, borderColor: 'divider', borderRadius: 1 }}>
      <svg
        width={W}
        height={H}
        viewBox={`0 0 ${W} ${H}`}
        style={{ display: 'block', maxWidth: '100%' }}
      >
        {data.edges.map((e, i) => {
          const a = at.get(e.from)
          const b = at.get(e.to)
          return a && b ? (
            <line
              key={i}
              x1={a[0]}
              y1={a[1]}
              x2={b[0]}
              y2={b[1]}
              stroke={e.kind === 'contains' ? '#b0bec5' : '#7e57c2'}
              strokeWidth={e.kind === 'contains' ? 1 : 1.4}
              strokeDasharray={e.kind === 'contains' ? undefined : '4 3'}
            >
              <title>{e.kind}</title>
            </line>
          ) : null
        })}
        {data.nodes.map((n) => {
          const p = at.get(n.id)
          return p ? (
            <g
              key={n.id}
              transform={`translate(${p[0]},${p[1]})`}
              style={{ cursor: 'pointer' }}
              role="button"
              tabIndex={0}
              aria-label={`${n.title} (${n.kind})`}
              onClick={() => onOpen(n.id)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault()
                  onOpen(n.id)
                }
              }}
            >
              <title>{`${n.title} (${n.kind}): ${n.summary}`}</title>
              <svg x={-9} y={-9} width={18} height={18} overflow="visible">
                <Glyph n={n} size={18} entity={entity} semantic={semantic} />
              </svg>
              <text
                y={n.id === data.centre ? 26 : 22}
                textAnchor="middle"
                fontSize={n.id === data.centre ? 12 : 10}
                fontWeight={n.id === data.centre ? 700 : 400}
                fill="currentColor"
              >
                {n.title.length > 24 ? n.title.slice(0, 23) + '…' : n.title}
              </text>
            </g>
          ) : null
        })}
      </svg>
    </Box>
  )
}

const Bars = ({
  title,
  data,
  onPick
}: {
  title: string
  data: Record<string, number>
  onPick?: (k: string) => void
}) => {
  const rows = Object.entries(data).slice(0, 12)
  const max = Math.max(1, ...rows.map(([, v]) => v))
  return (
    <Card variant="outlined">
      <CardContent>
        <Typography variant="subtitle2" gutterBottom>
          {title}
        </Typography>
        {rows.map(([k, v]) => (
          <Box
            key={k}
            sx={{ mb: 0.5, cursor: onPick ? 'pointer' : 'default' }}
            onClick={() => onPick?.(k)}
          >
            <Stack direction="row" justifyContent="space-between">
              <Typography variant="caption">{k}</Typography>
              <Typography variant="caption">{v}</Typography>
            </Stack>
            <LinearProgress variant="determinate" value={(100 * v) / max} />
          </Box>
        ))}
      </CardContent>
    </Card>
  )
}

const Problems = ({
  title,
  items,
  onOpen
}: {
  title: string
  items: { id: string; title: string; note?: string }[]
  onOpen: (id: string) => void
}) =>
  items.length ? (
    <Card variant="outlined">
      <CardContent>
        <Typography variant="subtitle2" gutterBottom>
          {`${title} (${items.length})`}
        </Typography>
        {items.slice(0, 12).map((i) => (
          <Typography key={i.id + (i.note ?? '')} variant="body2">
            <Link component="button" onClick={() => onOpen(i.id)}>
              {i.title}
            </Link>
            {i.note && <> {i.note}</>}
          </Typography>
        ))}
      </CardContent>
    </Card>
  ) : null

const AnalysisView = ({
  company,
  onOpen,
  onFilter
}: {
  company: string
  onOpen: (id: string) => void
  onFilter: (k: string, v: string) => void
}) => {
  const t = useT()
  const { data, error } = useLoad<Analysis>('knowledge.graphAnalyse', { company })
  if (error) return <Alert severity="error">{error}</Alert>
  if (!data) return <LoadingState />
  const tile = (label: string, value: ReactNode) => (
    <Card variant="outlined" sx={{ minWidth: 130, flex: 1 }}>
      <CardContent sx={{ py: 1 }}>
        <Typography variant="h5">{value}</Typography>
        <Typography variant="caption" color="text.secondary">
          {label}
        </Typography>
      </CardContent>
    </Card>
  )
  return (
    <Stack spacing={2}>
      <AuditPanel company={company} onOpen={onOpen} />
      <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
        {tile('nodes', data.total)}
        {tile('connections', data.links)}
        {tile('separate parts', data.parts.count)}
        {tile('largest part', data.parts.largest)}
        {tile('no owner', data.noOwner)}
      </Stack>
      <Box
        sx={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))',
          gap: 2
        }}
      >
        <Bars title="By kind" data={data.byKind} onPick={(k) => onFilter('kind', k)} />
        <Bars title="By level" data={data.byLevel} onPick={(k) => onFilter('level', k)} />
        <Bars title="By depth (tier)" data={data.byTier} onPick={(k) => onFilter('tier', k)} />
        <Bars
          title="By app"
          data={data.byApp}
          onPick={(k) => onFilter('app', k === 'none' ? '' : k)}
        />
        <Bars
          title="By division"
          data={data.byDivision}
          onPick={(k) => onFilter('division', k === 'none' ? '' : k)}
        />
      </Box>
      <Box
        sx={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))',
          gap: 2
        }}
      >
        <Card variant="outlined">
          <CardContent>
            <Typography variant="subtitle2" gutterBottom>
              {t('know.graph.hubs')}
            </Typography>
            {data.hubs.map((h) => (
              <Typography key={h.id} variant="body2">
                <Link component="button" onClick={() => onOpen(h.id)}>
                  {h.title}
                </Link>
                {` · ${h.connections}`}
              </Typography>
            ))}
          </CardContent>
        </Card>
        <Problems
          title="Hangs under a node that is not there"
          items={data.orphans.map((o) => ({
            id: o.id,
            title: o.title,
            note: `(parent ${o.parent})`
          }))}
          onOpen={onOpen}
        />
        <Problems title="Connected to nothing" items={data.unconnected} onOpen={onOpen} />
        <Problems
          title="Links to a node that is not there"
          items={data.brokenLinks.map((b) => ({
            id: b.src,
            title: b.src,
            note: `${b.rel} > ${b.dst}`
          }))}
          onOpen={onOpen}
        />
        <Problems title="Indexes with nothing below" items={data.emptyIndexes} onOpen={onOpen} />
        <Problems title="No explanation" items={data.noExplanation} onOpen={onOpen} />
        <Problems
          title="Indexes too wide (over 30 below)"
          items={data.wideIndexes.map((w) => ({
            id: w.id,
            title: w.title,
            note: `${w.children} below`
          }))}
          onOpen={onOpen}
        />
      </Box>
    </Stack>
  )
}

const WorkArtifact = ({ work }: { work: NonNullable<NonNullable<Detail['tracking']>['work']> }) => {
  const result = useLoad<{ content: string }>('studio.artifactRead', {
    projectId: work.projectId, path: work.artifact, version: work.version
  })
  if (result.error) return <Alert severity="info">{result.error}</Alert>
  if (!result.data) return <LoadingState />
  return <Box component="pre" sx={{ m: 0, p: 1.5, overflow: 'auto', maxHeight: 360, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', bgcolor: 'action.hover' }}>{result.data.content}</Box>
}

const EntityEvidence = ({ data, onOpen }: { data: Detail; onOpen: (id: string) => void }) => {
  const [showArtifact, setShowArtifact] = useState(false)
  const { aliases, evidence, work, legacy } = data.tracking ?? {}
  return (
    <Stack spacing={1.5}>
      <Typography variant="body2" color="text.secondary">Entity ID <Box component="code">{data.id}</Box></Typography>
      {legacy && <Typography variant="caption" color="text.secondary">{`Mapped from legacy story ${legacy.storyId} · run ${legacy.runId} · mapping task ${legacy.migrationTaskId}`}</Typography>}
      {!!aliases?.length && (
        <Stack direction="row" spacing={0.5} useFlexGap flexWrap="wrap" alignItems="center">
          <Typography variant="body2">Aliases</Typography>
          {aliases.map((alias) => <Chip key={alias} size="small" variant="outlined" label={alias} />)}
        </Stack>
      )}
      {(!!evidence?.length || !!data.sources.length) && (
        <Stack spacing={0.75}>
          <Typography variant="subtitle2">Source evidence</Typography>
          {evidence?.map((item, index) => (
            <Box key={`${item.source}:${item.start}:${index}`} sx={{ borderLeft: 2, borderColor: 'divider', pl: 1.25 }}>
              {item.source.startsWith('graph:') ? (
                <Link component="button" onClick={() => onOpen(item.source.slice(6))}>{item.title}</Link>
              ) : <Typography variant="body2">{item.title}</Typography>}
              <Typography variant="body2">{item.quote}</Typography>
              <Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>
                {item.source} · revision {item.revision.slice(0, 12)} · offset {item.start} · task {item.taskId}
              </Typography>
            </Box>
          ))}
          {data.sources.map((source) => <Typography key={source} variant="caption" color="text.secondary">{source}</Typography>)}
        </Stack>
      )}
      {work && (
        <Stack spacing={0.75}>
          <Typography variant="subtitle2">Yojana work</Typography>
          <Typography variant="body2">Project {work.projectId} · Story {work.storyId} · Run {work.runId}</Typography>
          <Typography variant="body2">Writer task {work.taskId} · Graph write {work.publishTaskId}</Typography>
          <Box>
            <Button size="small" onClick={() => setShowArtifact((show) => !show)}>
              {showArtifact ? 'Hide writer output' : `Open writer output · revision ${work.version}`}
            </Button>
          </Box>
          {showArtifact && <WorkArtifact work={work} />}
        </Stack>
      )}
    </Stack>
  )
}

const Page = ({
  company,
  id,
  onOpen,
  entityLayer
}: {
  company: string
  id: string
  onOpen: (id: string) => void
  entityLayer?: EntityLayer
}) => {
  const t = useT()
  const { data, error } = useLoad<Detail>('knowledge.graphGet', { company, id })
  const [hops, setHops] = useState(1)
  const map = useLoad<MapData>('knowledge.graphMap', { company, id, hops, view: entityLayer })
  if (error) return <Alert severity="error">{error}</Alert>
  if (!data) return <LoadingState />
  const topic = map.data?.nodes.find((node) => node.id === id)?.topic
  const out = data.links.reduce<Record<string, Detail['links']>>(
    (a, l) => ({ ...a, [l.rel]: [...(a[l.rel] ?? []), l] }),
    {}
  )
  const into = data.linkedFrom.reduce<Record<string, Detail['linkedFrom']>>(
    (a, l) => ({ ...a, [l.rel]: [...(a[l.rel] ?? []), l] }),
    {}
  )
  return (
    <Stack spacing={2}>
      <Breadcrumbs>
        <Link component="button" onClick={() => onOpen('')}>
          {t('know.graph.top')}
        </Link>
        {data.path.map((p) => (
          <Link key={p.id} component="button" onClick={() => onOpen(p.id)}>
            {p.title}
          </Link>
        ))}
        <Typography color="text.primary">{data.title}</Typography>
      </Breadcrumbs>
      <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
        <Suite look={data.look} />
        <Glyph n={{ ...data, topic }} size={22} entity={!!entityLayer} semantic={entityLayer === 'semantic'} />
        <Typography variant="h6">{data.title}</Typography>
        <Chip size="small" label={data.kind} />
        {entityLayer === 'semantic' && <Chip size="small" variant="outlined" label={topic?.label ?? 'Ungrouped'} sx={{ borderColor: topic ? topicColor(topic.id) : GREY }} />}
        <Tooltip title={TIERS[data.tier] ?? data.tier}>
          <Chip size="small" variant="outlined" label={data.tier} />
        </Tooltip>
        {data.app && <Chip size="small" variant="outlined" label={data.app} />}
        {data.division && <Chip size="small" variant="outlined" label={data.division} />}
        {data.owner && <Chip size="small" variant="outlined" label={`owner: ${data.owner}`} />}
      </Stack>
      {data.summary && <Typography>{data.summary}</Typography>}
      {entityLayer && <EntityEvidence key={data.id} data={data} onOpen={onOpen} />}
      {!entityLayer && data.children.length > 0 && (
        <Stack spacing={1}>
          <Typography variant="subtitle2">{`${t('know.graph.below')} (${data.children.length})`}</Typography>
          {data.children.map((c) => (
            <NodeRow key={c.id} n={c} onOpen={onOpen} />
          ))}
        </Stack>
      )}
      {(data.links.length > 0 || data.linkedFrom.length > 0) && (
        <Box>
          <Typography variant="subtitle2" gutterBottom>
            {t('know.graph.connections')}
          </Typography>
          <Stack spacing={0.5}>
            {Object.entries(out).map(([rel, list]) => (
              <Stack
                key={'o' + rel}
                direction="row"
                spacing={0.5}
                alignItems="center"
                flexWrap="wrap"
                useFlexGap
              >
                <Chip size="small" color="secondary" label={`${rel} →`} />
                {list.map((l) => (
                  <Chip
                    key={l.to}
                    size="small"
                    variant="outlined"
                    color={l.missing ? 'warning' : 'default'}
                    label={l.title}
                    onClick={() => !l.missing && onOpen(l.to)}
                  />
                ))}
              </Stack>
            ))}
            {Object.entries(into).map(([rel, list]) => (
              <Stack
                key={'i' + rel}
                direction="row"
                spacing={0.5}
                alignItems="center"
                flexWrap="wrap"
                useFlexGap
              >
                <Chip size="small" label={`← ${rel}`} />
                {list.map((l) => (
                  <Chip
                    key={l.from}
                    size="small"
                    variant="outlined"
                    label={l.title}
                    onClick={() => onOpen(l.from)}
                  />
                ))}
              </Stack>
            ))}
          </Stack>
        </Box>
      )}
      <Box>
        <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1 }}>
          <Typography variant="subtitle2" sx={{ flex: 1 }}>
            {t('know.graph.map')}
          </Typography>
          <TextField
            select
            size="small"
            label="Steps out"
            value={hops}
            onChange={(e) => setHops(Number(e.target.value))}
            sx={{ width: 110 }}
          >
            {(entityLayer ? [1, 2] : [1, 2, 3]).map((h) => (
              <MenuItem key={h} value={h}>
                {h}
              </MenuItem>
            ))}
          </TextField>
        </Stack>
        {map.error ? <Alert severity="error">{map.error}</Alert> : map.data ? <MapPicture data={map.data} onOpen={onOpen} entity={!!entityLayer} semantic={entityLayer === 'semantic'} /> : <LoadingState />}
      </Box>
      {data.body && (
        <Box>
          <Typography variant="subtitle2" gutterBottom>
            {t('know.graph.detail')}
          </Typography>
          <MarkdownBody content={data.body} linkMode="text" />
        </Box>
      )}
      {!entityLayer && <Typography variant="caption" color="text.secondary">
        {data.by ? `written by ${data.by}` : ''}
        {data.sources.length ? ` · from ${data.sources.join(', ')}` : ''}
      </Typography>}
    </Stack>
  )
}

const EntityList = ({ company, layer, q, kind, onOpen }: { company: string; layer: EntityLayer; q: string; kind: string; onOpen: (id: string) => void }) => {
  const result = useLoad<{ nodes: GCard[] }>('knowledge.graphSearch', { company, view: layer, q, kind, limit: 60 })
  if (result.error) return <Alert severity="error">{result.error}</Alert>
  if (!result.data) return <LoadingState />
  if (!result.data.nodes.length) return <Alert severity="info">No matching entities in this layer.</Alert>
  const groups = new Map<string, GCard[]>()
  for (const node of result.data.nodes) {
    const key = layer === 'semantic' ? node.topic?.id ?? '' : ''
    const members = groups.get(key)
    if (members) members.push(node)
    else groups.set(key, [node])
  }
  return (
    <Stack spacing={1} sx={{ maxHeight: { md: '75vh' }, overflowY: 'auto' }}>
      <Typography variant="caption" color="text.secondary">{result.data.nodes.length === 60 ? 'First 60 entities. Narrow the search to see others.' : `${result.data.nodes.length} entities`}</Typography>
      {Array.from(groups).map(([key, members]) => (
        <Stack key={key} spacing={0.75}>
          {layer === 'semantic' && <Typography variant="subtitle2" sx={{ borderLeft: 3, borderColor: key ? topicColor(key) : GREY, pl: 1 }}>
            {members[0].topic?.label ?? 'Ungrouped'}
          </Typography>}
          {members.map((node) => <NodeRow key={node.id} n={node} onOpen={onOpen} entity semantic={layer === 'semantic'} />)}
        </Stack>
      ))}
    </Stack>
  )
}

const EntityExplorer = ({ company }: { company: string }) => {
  const [layer, setLayer] = useState<EntityLayer>('terminology')
  const [id, setId] = useState('')
  const [q, setQ] = useState('')
  const [kind, setKind] = useState('')
  return (
    <Stack spacing={2}>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
        <TextField select size="small" label="Graph layer" value={layer} onChange={(e) => {
          setLayer(e.target.value as EntityLayer)
          setId('')
          setKind('')
        }}>
          {Object.entries(ENTITY_LAYERS).map(([key, view]) => <MenuItem key={key} value={key}>{view.title}</MenuItem>)}
        </TextField>
        <TextField size="small" label="Search entities or aliases" value={q} onChange={(e) => setQ(e.target.value)} />
        <TextField select size="small" label="Entity type" value={kind} onChange={(e) => setKind(e.target.value)} sx={{ minWidth: 130 }}>
          <MenuItem value="">All types</MenuItem>
          {ENTITY_LAYERS[layer].kinds.map((key) => <MenuItem key={key} value={key}>{key}</MenuItem>)}
        </TextField>
      </Stack>
      {layer === 'semantic' && <Typography variant="caption" color="text.secondary">Color shows the linked topic. Shape and label show the entity type.</Typography>}
      <Stack direction="row" spacing={1.5} flexWrap="wrap" useFlexGap aria-label="Entity type legend">
        {ENTITY_LAYERS[layer].kinds.map((key) => (
          <Stack key={key} direction="row" spacing={0.5} alignItems="center">
            <Glyph n={{ kind: key, tier: 'normal', look: {} }} entity semantic={layer === 'semantic'} />
            <Typography variant="caption">{key}</Typography>
          </Stack>
        ))}
      </Stack>
      <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: 'minmax(220px, 1fr) minmax(0, 2fr)' } }}>
        <EntityList key={`${layer}:${q}:${kind}`} company={company} layer={layer} q={q} kind={kind} onOpen={setId} />
        <Box sx={{ minWidth: 0 }}>
          {id ? <Page key={`${layer}:${id}`} company={company} id={id} entityLayer={layer} onOpen={setId} /> : (
            <Typography variant="body2" color="text.secondary">Select an entity to see its connections, sources and Yojana work.</Typography>
          )}
        </Box>
      </Box>
    </Stack>
  )
}

/** The knowledge graph of a company: browse by index, search and filter, read a node with its connections, see the map, analyse. */
export const KnowledgeGraph = ({ app }: { app: string }) => {
  const t = useT()
  const [view, setView] = useState('browse')
  const [id, setId] = useState('')
  const [q, setQ] = useState('')
  const [f, setF] = useState<Record<string, string>>({})
  const [building, setBuilding] = useState('')
  const filtering = q.trim() !== '' || Object.values(f).some(Boolean)
  const top = useLoad<{ nodes: GCard[] }>('knowledge.graphTree', { company: app }, !!app)
  const found = useLoad<{ nodes: GCard[] }>(
    'knowledge.graphSearch',
    { company: app, q, ...f, limit: 100 },
    !!app && filtering
  )
  const whole = useLoad<MapData>(
    'knowledge.graphMap',
    { company: app },
    !!app && view === 'map' && !id
  )
  if (!app) return <Alert severity="info">{t('know.company.pick')}</Alert>
  const open = (to: string) => {
    setId(to)
    setQ('')
    setF({})
    if (view !== 'browse') setView('browse')
  }
  const setFilter = (k: string, v: string) => {
    setF((x) => ({ ...x, [k]: v }))
    setView('browse')
    setId('')
  }
  const build = async () => {
    setBuilding('Building the first levels from Samanvaya…')
    const r = await op<{ nodes: number }>('knowledge.graphBuild', { company: app })
    setBuilding(r.isError ? r.statusMessage : `Built ${r.data?.nodes ?? 0} nodes.`)
    refreshKnowledge()
  }
  if (top.error) return <Alert severity="error">{top.error}</Alert>
  if (!top.data) return <LoadingState />
  if (top.data.nodes.length === 0)
    return (
      <Stack spacing={2}>
        <Alert severity="info">{t('know.graph.empty')}</Alert>
        <Box>
          <Button variant="contained" onClick={() => void build()}>
            {t('know.graph.build')}
          </Button>
        </Box>
        {building && <Alert severity="info">{building}</Alert>}
      </Stack>
    )
  const start = id || (!filtering ? top.data.nodes[0]?.id : '')
  return (
    <Stack spacing={2}>
      {view !== 'entities' && <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap alignItems="center">
        <TextField
          size="small"
          label="Search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          sx={{ minWidth: 220 }}
        />
        <TextField
          select
          size="small"
          label="Kind"
          value={f.kind ?? ''}
          onChange={(e) => setFilter('kind', e.target.value)}
          sx={{ minWidth: 120 }}
        >
          <MenuItem value="">{t('know.graph.any')}</MenuItem>
          {KINDS.map((k) => (
            <MenuItem key={k} value={k}>
              {k}
            </MenuItem>
          ))}
        </TextField>
        <TextField
          select
          size="small"
          label="Depth"
          value={f.tier ?? ''}
          onChange={(e) => setFilter('tier', e.target.value)}
          sx={{ minWidth: 120 }}
        >
          <MenuItem value="">{t('know.graph.any')}</MenuItem>
          {Object.entries(TIERS).map(([k, v]) => (
            <MenuItem key={k} value={k}>
              {v}
            </MenuItem>
          ))}
        </TextField>
        <TextField
          size="small"
          label="App"
          value={f.app ?? ''}
          onChange={(e) => setFilter('app', e.target.value)}
          sx={{ width: 130 }}
        />
        <TextField
          size="small"
          label="Division"
          value={f.division ?? ''}
          onChange={(e) => setFilter('division', e.target.value)}
          sx={{ width: 150 }}
        />
        <TextField
          size="small"
          label="Owner"
          value={f.owner ?? ''}
          onChange={(e) => setFilter('owner', e.target.value)}
          sx={{ width: 150 }}
        />
        {filtering && (
          <Button
            size="small"
            onClick={() => {
              setQ('')
              setF({})
            }}
          >
            {t('know.graph.clear')}
          </Button>
        )}
        <Box sx={{ flex: 1 }} />
        <Button size="small" onClick={() => void build()}>
          {t('know.graph.refresh')}
        </Button>
      </Stack>}
      {building && (
        <Alert severity="info" onClose={() => setBuilding('')}>
          {building}
        </Alert>
      )}
      <Tabs value={view} onChange={(_, v) => setView(v as string)}>
        <Tab value="browse" label="Browse" />
        <Tab value="entities" label="Entities" />
        <Tab value="map" label="Map" />
        <Tab value="analysis" label="Analysis" />
      </Tabs>
      {view === 'entities' && <EntityExplorer company={app} />}
      {view === 'analysis' && <AnalysisView company={app} onOpen={open} onFilter={setFilter} />}
      {view === 'map' &&
        (id ? (
          <Page company={app} id={id} onOpen={open} />
        ) : whole.data ? (
          <MapPicture data={whole.data} onOpen={open} />
        ) : (
          <LoadingState />
        ))}
      {view === 'browse' &&
        (filtering ? (
          found.error ? (
            <Alert severity="error">{found.error}</Alert>
          ) : !found.data ? (
            <LoadingState />
          ) : (
            <Stack spacing={1}>
              <Typography variant="caption" color="text.secondary">
                {`${found.data.nodes.length} ${t('know.graph.found')}`}
              </Typography>
              {found.data.nodes.map((n) => (
                <NodeRow key={n.id} n={n} onOpen={open} />
              ))}
            </Stack>
          )
        ) : (
          start && <Page company={app} id={start} onOpen={open} />
        ))}
      {view !== 'entities' && <Typography variant="caption" color="text.secondary" component="div">
        {t('know.graph.legend')}
      </Typography>}
    </Stack>
  )
}
