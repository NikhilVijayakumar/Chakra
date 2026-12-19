// The Stores, Data, Knowledge and Memory screens of the Knowledge workspace, and the full page a document opens in.
// Stores are shown in groups: the common ones, and each app's own. Each group has a colour and each store a shade of it, so a document is known at a glance by where it belongs.
// All of it comes from the one health report (`knowledge.health`); the text of a document comes from `knowledge.doc`.
import {
  Alert,
  Box,
  Breadcrumbs,
  Button,
  Chip,
  Link,
  Stack,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Tabs,
  TextField,
  Tooltip,
  Typography
} from '@mui/material'
import { LoadingState, MarkdownBody } from '@nikhilvijayakumar/prati'
import { createContext, useContext, useMemo, useState, type ReactNode } from 'react'
import {
  EDGE,
  StatusChip,
  useHealth,
  useHealthPeople,
  type DocLook,
  type Health,
  type HealthPerson,
  type HealthStore,
  type NetEdge,
  type NetNode
} from './KnowledgeViews'
import { op, useLoad, useT } from './knowledgeKit'

const SHOWN = 200 // a list shows this many rows; search narrows it
const GREY = '#90a4ae'

/** Each store's rows, the whole list cut at SHOWN rows. */
const cut = <T extends { store: string }>(
  stores: { id: string }[],
  docs: T[]
): Map<string, { all: number; mine: T[] }> => {
  let room = SHOWN
  return new Map(
    stores.map((s) => {
      const all = docs.filter((d) => d.store === s.id)
      const mine = all.slice(0, room)
      room -= mine.length
      return [s.id, { all: all.length, mine }]
    })
  )
}

// ---- groups and colours

const colorOf = (h: Health, store: string): string =>
  h.stores.find((s) => s.id === store)?.color || GREY
interface Group {
  name: string
  color: string
  suite: string
  stores: HealthStore[]
}
/** The stores in their groups: Common first, then each app's own. */
const groupsOf = (stores: HealthStore[]): Group[] => {
  const by = new Map<string, HealthStore[]>()
  stores.forEach((s) => by.set(s.group || 'Common', [...(by.get(s.group || 'Common') ?? []), s]))
  return [...by]
    .sort(([a], [b]) => (a === 'Common' ? -1 : b === 'Common' ? 1 : a.localeCompare(b)))
    .map(([name, list]) => ({
      name,
      color: list[0]?.color || GREY,
      suite: list[0]?.suite || '',
      stores: list
    }))
}

const Dot = ({ color, size = 10 }: { color: string; size?: number }) => (
  <Box
    component="span"
    sx={{
      display: 'inline-block',
      width: size,
      height: size,
      borderRadius: '50%',
      bgcolor: color,
      flexShrink: 0
    }}
  />
)

// ---- symbols: what a document is, drawn the same in lists and in the map

type Shape = 'circle' | 'diamond' | 'square' | 'star' | 'hexagon' | 'ring' | 'store'
type Tier = 'short' | 'normal' | 'deep'
const TIER_SHAPE: Record<Tier, Shape> = { short: 'diamond', normal: 'circle', deep: 'square' }
const TIER_COLOR = { short: 'info', normal: 'success', deep: 'default' } as const

const poly = (x: number, y: number, r: number, n: number, turn = -Math.PI / 2, inner = 1): string =>
  Array.from({ length: n * (inner === 1 ? 1 : 2) }, (_, i) => {
    const k = inner === 1 ? i : i / 2
    const rr = inner === 1 || i % 2 === 0 ? r : r * inner
    const a = turn + (2 * Math.PI * k) / n
    return `${(x + rr * Math.cos(a)).toFixed(1)},${(y + rr * Math.sin(a)).toFixed(1)}`
  }).join(' ')

const shape = (
  kind: Shape,
  x: number,
  y: number,
  r: number,
  fill: string,
  stroke = 'none',
  dash?: string
): ReactNode => {
  const common = { fill, stroke, strokeWidth: 1.6, strokeDasharray: dash }
  if (kind === 'diamond') return <polygon points={poly(x, y, r * 1.25, 4)} {...common} />
  if (kind === 'square')
    return <rect x={x - r} y={y - r} width={2 * r} height={2 * r} rx={2} {...common} />
  if (kind === 'star')
    return <polygon points={poly(x, y, r * 1.35, 5, -Math.PI / 2, 0.45)} {...common} />
  if (kind === 'hexagon') return <polygon points={poly(x, y, r * 1.15, 6, 0)} {...common} />
  if (kind === 'store')
    return (
      <rect x={x - r * 1.3} y={y - r * 0.8} width={r * 2.6} height={r * 1.6} rx={3} {...common} />
    )
  if (kind === 'ring') return <circle cx={x} cy={y} r={r} {...common} fill="none" stroke={fill} />
  return <circle cx={x} cy={y} r={r} {...common} />
}
const Glyph = ({
  kind,
  color = GREY,
  size = 14
}: {
  kind: Shape
  color?: string
  size?: number
}) => (
  <svg width={size} height={size} viewBox="-8 -8 16 16" style={{ flexShrink: 0 }}>
    {shape(kind, 0, 0, 5.5, color)}
  </svg>
)

// An owner may set a document's tier; else it follows from use: deep when its store is archived, short-term when someone read it lately, else normal.
const tierOf = (n: NetNode, recent: Set<string>): Tier =>
  n.tier === 'short' || n.tier === 'normal' || n.tier === 'deep'
    ? n.tier
    : n.archived
      ? 'deep'
      : recent.has(n.id)
        ? 'short'
        : 'normal'
const recentOf = (h: Health): Set<string> =>
  new Set(h.network.edges.filter((e) => e.kind === 'read').map((e) => e.to))
const shapeOf = (n: NetNode, recent: Set<string>): Shape =>
  n.kind === 'person'
    ? 'hexagon'
    : n.kind === 'store'
      ? 'store'
      : n.kind === 'memory'
        ? 'star'
        : n.kind === 'data' || n.kind === 'missing'
          ? 'ring'
          : TIER_SHAPE[tierOf(n, recent)]

// A bundle (Dharma, Karma, Riddhi, Vyasa) is a symbol, an app is a colour, a division is a border round the app's colour (round or square, in a shade of it).
const SUITE: Record<string, { glyph: string; label: string }> = {
  dharma: { glyph: '☸', label: 'Dharma' },
  karma: { glyph: '⚙', label: 'Karma' },
  riddhi: { glyph: '✦', label: 'Riddhi' },
  vyasa: { glyph: '✎', label: 'Vyasa' }
}
const Mark = ({
  color,
  suite,
  ring,
  size = 10
}: {
  color: string
  suite?: string
  ring?: { color: string; shape: string }
  size?: number
}) => (
  <Box
    component="span"
    sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5, flexShrink: 0 }}
  >
    {suite && SUITE[suite] && (
      <Tooltip title={SUITE[suite].label}>
        <Box component="span" sx={{ fontSize: size + 4, lineHeight: 1, color }}>
          {SUITE[suite].glyph}
        </Box>
      </Tooltip>
    )}
    {ring ? (
      <Box
        component="span"
        sx={{
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          width: size + 8,
          height: size + 8,
          border: 2,
          borderColor: ring.color,
          borderRadius: ring.shape === 'circle' ? '50%' : '3px'
        }}
      >
        <Dot color={color} size={size - 2} />
      </Box>
    ) : (
      <Dot color={color} size={size} />
    )}
  </Box>
)

/** A document's mark: its own app colour, bundle symbol and division border when its header says them, else those of its store. */
const markOf = (look: DocLook | undefined, store?: HealthStore) => ({
  color: look?.color || store?.color || GREY,
  suite: look?.suite && look.suite !== 'none' ? look.suite : store?.suite,
  ring: look?.division
    ? { color: look.divisionColor || GREY, shape: look.divisionShape || 'circle' }
    : undefined
})

/** The division border round a map symbol, when the document's header names a division. */
const ring = (look: DocLook | undefined, x: number, y: number, r: number): ReactNode =>
  look?.division ? (
    look.divisionShape === 'square' ? (
      <rect
        x={x - r}
        y={y - r}
        width={2 * r}
        height={2 * r}
        rx={3}
        fill="none"
        stroke={look.divisionColor || GREY}
        strokeWidth={2.4}
      />
    ) : (
      <circle
        cx={x}
        cy={y}
        r={r}
        fill="none"
        stroke={look.divisionColor || GREY}
        strokeWidth={2.4}
      />
    )
  ) : null

const Legend = () => {
  const t = useT()
  const items: [Shape, string][] = [
    ['diamond', 'know.tier.short'],
    ['circle', 'know.tier.normal'],
    ['square', 'know.tier.deep'],
    ['star', 'know.legend.memory'],
    ['ring', 'know.legend.data'],
    ['hexagon', 'know.legend.person'],
    ['store', 'know.legend.store']
  ]
  return (
    <Stack direction="row" spacing={2} flexWrap="wrap" useFlexGap sx={{ py: 1 }}>
      {items.map(([k, label]) => (
        <Stack key={label} direction="row" spacing={0.5} alignItems="center">
          <Glyph kind={k} />
          <Typography variant="caption">{t(label)}</Typography>
        </Stack>
      ))}
      <Stack direction="row" spacing={1} alignItems="center">
        {Object.entries(SUITE).map(([k, v]) => (
          <Typography key={k} variant="caption">{`${v.glyph} ${v.label}`}</Typography>
        ))}
        <Typography variant="caption" color="text.secondary">
          {t('know.legend.suite')}
        </Typography>
      </Stack>
      <Stack direction="row" spacing={0.5} alignItems="center">
        <Mark color="#90a4ae" ring={{ color: '#455a64', shape: 'circle' }} size={8} />
        <Mark color="#90a4ae" ring={{ color: '#455a64', shape: 'square' }} size={8} />
        <Typography variant="caption">{t('know.legend.division')}</Typography>
      </Stack>
    </Stack>
  )
}

// ---- the full page of one document

type From = 'data' | 'knowledge' | 'memory'
const DetailCtx = createContext<(id: string, from: From) => void>(() => undefined)
const useOpen = () => useContext(DetailCtx)

interface Doc {
  id: string
  title: string
  body: string
  status: string
  by: string
  updated: string
  from: string[]
  look?: DocLook
  owner?: string
  checked?: string
  tier?: string
  via?: string
}

/** A document, read as Markdown. */
const DocPane = ({ id, after, gone }: { id: string; after?: () => void; gone?: () => void }) => {
  const t = useT()
  const { data, error, reload } = useLoad<Doc>('knowledge.doc', { id })
  const [editing, setEditing] = useState<string | null>(null)
  const [note, setNote] = useState('')
  if (error) return <Alert severity="error">{error}</Alert>
  if (!data) return <LoadingState />
  // What an owner may do with it: say it is right, correct it, set how deep it is, or share it with everyone in the company. Each change is traced (knowledge file-*).
  const act = async (name: string, payload: Record<string, unknown>, leave = false) => {
    const r = await op(name, { id, ...payload })
    setNote(r.isError ? r.statusMessage : '')
    if (r.isError) return
    setEditing(null)
    after?.()
    if (leave) gone?.()
    else reload()
  }
  return (
    <Stack spacing={1.5}>
      <Typography variant="h5">{data.title}</Typography>
      <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap alignItems="center">
        {data.owner && (
          <Chip size="small" variant="outlined" label={`${t('know.doc.owner')}: ${data.owner}`} />
        )}
        <Chip
          size="small"
          color={data.checked ? 'success' : 'warning'}
          variant={data.checked ? 'filled' : 'outlined'}
          label={
            data.checked ? `${t('know.doc.checked')} · ${data.checked}` : t('know.doc.unchecked')
          }
        />
        {data.via && (
          <Chip size="small" variant="outlined" label={`${t('know.doc.via')}: ${data.via}`} />
        )}
        <Button
          size="small"
          onClick={() => void act('knowledge.fileEdit', { checked: !data.checked })}
        >
          {t(data.checked ? 'know.doc.unmark' : 'know.doc.markChecked')}
        </Button>
        <Button size="small" onClick={() => setEditing(data.body)}>
          {t('know.doc.edit')}
        </Button>
        <Button size="small" onClick={() => void act('knowledge.fileShare', {}, true)}>
          {t('know.doc.share')}
        </Button>
        <TextField
          select
          size="small"
          sx={{ minWidth: 130 }}
          label={t('know.doc.tier')}
          value={data.tier ?? ''}
          onChange={(e) =>
            void act('knowledge.fileEdit', { set: { tier: e.target.value || null } })
          }
          slotProps={{ select: { native: true }, inputLabel: { shrink: true } }}
        >
          <option value="">{t('know.doc.tierAuto')}</option>
          <option value="short">{t('know.tier.short')}</option>
          <option value="normal">{t('know.tier.normal')}</option>
          <option value="deep">{t('know.tier.deep')}</option>
        </TextField>
      </Stack>
      {note && <Alert severity="error">{note}</Alert>}
      {editing !== null && (
        <Stack spacing={1}>
          <TextField
            multiline
            minRows={10}
            fullWidth
            value={editing}
            onChange={(e) => setEditing(e.target.value)}
          />
          <Stack direction="row" spacing={1}>
            <Button
              variant="contained"
              size="small"
              onClick={() => void act('knowledge.fileEdit', { text: editing })}
            >
              {t('know.doc.save')}
            </Button>
            <Button size="small" onClick={() => setEditing(null)}>
              {t('know.doc.cancel')}
            </Button>
          </Stack>
        </Stack>
      )}
      <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
        <Chip
          size="small"
          label={t(`know.doc.${data.status}`)}
          color={data.status === 'draft' ? 'warning' : 'success'}
        />
        {data.look?.division && (
          <Chip
            size="small"
            variant="outlined"
            icon={<Mark {...markOf(data.look)} size={8} />}
            label={`${data.look.app ?? ''} · ${data.look.division}`}
          />
        )}
        {data.by && (
          <Chip size="small" variant="outlined" label={`${t('know.doc.by')} ${data.by}`} />
        )}
        {data.updated && <Chip size="small" variant="outlined" label={data.updated} />}
        {data.from.length > 0 && (
          <Chip
            size="small"
            variant="outlined"
            label={`${t('know.doc.from')}: ${data.from.join(', ')}`}
          />
        )}
      </Stack>
      <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 1, p: { xs: 2, md: 3 } }}>
        <MarkdownBody content={data.body || t('know.doc.empty')} linkMode="text" />
      </Box>
    </Stack>
  )
}

const W = 720
const H = 400
const short = (s: string, n = 26) => (s.length > n ? `${s.slice(0, n - 1)}…` : s)

/** The map of one piece of knowledge: it in the middle; around it the data it was made from, the store it is in, the people who wrote or read it, and the knowledge made from it.
 *  A colour is the store it belongs to, a symbol is what it is. Only links the documents themselves state are drawn. */
const KnowledgeMap = ({
  h,
  id,
  onPick
}: {
  h: Health
  id: string
  onPick: (id: string) => void
}) => {
  const t = useT()
  const { nodes, edges } = h.network
  const recent = useMemo(() => recentOf(h), [h])
  const byId = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes])
  const around = useMemo(() => {
    const seen = new Map<string, { kind: string; out: boolean }>()
    edges.forEach((e: NetEdge) => {
      const other = e.from === id ? e.to : e.to === id ? e.from : ''
      if (other && !seen.has(other)) seen.set(other, { kind: e.kind, out: e.from === id })
    })
    return [...seen].slice(0, 28)
  }, [id, edges])
  const me = byId.get(id)
  const open = (n?: NetNode) => n && ['data', 'common', 'private', 'own', 'memory'].includes(n.kind)
  return (
    <Stack>
      <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 1 }}>
        <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ display: 'block' }}>
          {around.map(([o, link], i) => {
            const a = (2 * Math.PI * i) / around.length - Math.PI / 2
            const x = W / 2 + (W / 2 - 90) * Math.cos(a)
            const y = H / 2 + (H / 2 - 40) * Math.sin(a)
            const n = byId.get(o)
            const style = EDGE[link.kind] ?? EDGE.extra
            const c =
              n?.kind === 'person'
                ? '#78909c'
                : n?.kind === 'missing'
                  ? '#d32f2f'
                  : n?.look?.color || colorOf(h, n?.store ?? '')
            return (
              <g
                key={o}
                style={{ cursor: open(n) ? 'pointer' : 'default' }}
                onClick={() => open(n) && onPick(o)}
              >
                <line
                  x1={W / 2}
                  y1={H / 2}
                  x2={x}
                  y2={y}
                  stroke={style.color}
                  strokeWidth={style.width ?? 1}
                  strokeDasharray={style.dash}
                />
                {n
                  ? shape(
                      shapeOf(n, recent),
                      x,
                      y,
                      9,
                      c,
                      n.kind === 'missing' ? '#d32f2f' : 'none',
                      n.kind === 'missing' ? '3 2' : undefined
                    )
                  : null}
                {ring(n?.look, x, y, 14)}
                <text
                  x={x}
                  y={y + (y > H / 2 ? 24 : -16)}
                  textAnchor="middle"
                  fontSize="11"
                  fill="currentColor"
                >
                  {short(n?.title ?? o)}
                </text>
                <text
                  x={x}
                  y={y + (y > H / 2 ? 36 : -28)}
                  textAnchor="middle"
                  fontSize="9"
                  fill="#888"
                >{`${t(style.label ?? link.kind)} · ${t(`know.kind.${n?.kind ?? 'missing'}`)}`}</text>
              </g>
            )
          })}
          {me &&
            shape(
              shapeOf(me, recent),
              W / 2,
              H / 2,
              15,
              me.look?.color || colorOf(h, me.store),
              'currentColor'
            )}
          {ring(me?.look, W / 2, H / 2, 24)}
          <text
            x={W / 2}
            y={H / 2 + 34}
            textAnchor="middle"
            fontSize="12"
            fontWeight="600"
            fill="currentColor"
          >
            {short(me?.title ?? '', 40)}
          </text>
        </svg>
      </Box>
      {around.length === 0 && (
        <Typography variant="caption" color="text.secondary">
          {t('know.link.none')}
        </Typography>
      )}
      <Legend />
    </Stack>
  )
}

const FROM_TAB: Record<From, string> = {
  data: 'know.tab.data',
  knowledge: 'know.tab.knowledge',
  memory: 'know.tab.memory'
}

/** Around the tabs: a document opens on a page of its own, with a path back. The tabs stay as they were, so going back lands where you left. */
export const DetailProvider = ({
  app,
  only,
  children
}: {
  app: string
  only: string[]
  children: ReactNode
}) => {
  const t = useT()
  const { data: h, reload: reloadHealth } = useHealth(app, only)
  const [shown, setShown] = useState<{ id: string; from: From } | null>(null)
  const open = (id: string, from: From) => setShown({ id, from })
  const store = shown ? h?.stores.find((s) => s.id === shown.id.split('/')[0]) : undefined
  const node = shown ? h?.network.nodes.find((n) => n.id === shown.id) : undefined
  return (
    <DetailCtx.Provider value={open}>
      {shown && (
        <Stack spacing={2} sx={{ py: 2 }}>
          <Breadcrumbs>
            <Link component="button" underline="hover" onClick={() => setShown(null)}>
              {t(FROM_TAB[shown.from])}
            </Link>
            <Stack direction="row" spacing={0.75} alignItems="center">
              <Mark color={store?.color || GREY} suite={store?.suite} />
              <Typography color="text.secondary">
                {store?.title ?? shown.id.split('/')[0]}
              </Typography>
            </Stack>
            <Typography color="text.primary">{node?.title ?? shown.id.split('/').pop()}</Typography>
          </Breadcrumbs>
          <Box>
            <Button
              size="small"
              onClick={() => setShown(null)}
            >{`← ${t(FROM_TAB[shown.from])}`}</Button>
          </Box>
          <DocPane key={shown.id} id={shown.id} after={reloadHealth} gone={() => setShown(null)} />
          {shown.from !== 'data' && h && (
            <Stack spacing={1}>
              <Typography variant="h6">{t('know.map')}</Typography>
              <KnowledgeMap h={h} id={shown.id} onPick={(id) => open(id, shown.from)} />
            </Stack>
          )}
        </Stack>
      )}
      <Box sx={{ display: shown ? 'none' : 'block' }}>{children}</Box>
    </DetailCtx.Provider>
  )
}

// ---- lists

const Row = ({ onClick, children }: { onClick?: () => void; children: ReactNode }) => (
  <Stack
    direction="row"
    spacing={1}
    alignItems="center"
    onClick={onClick}
    sx={{
      px: 1,
      py: 0.5,
      cursor: onClick ? 'pointer' : 'default',
      borderRadius: 1,
      '&:hover': onClick ? { bgcolor: 'action.hover' } : undefined
    }}
  >
    {children}
  </Stack>
)

const GroupHead = ({ g, count }: { g: Group; count: number }) => (
  <Stack
    direction="row"
    spacing={1}
    alignItems="center"
    sx={{ borderBottom: 2, borderColor: g.color, pb: 0.5, mt: 2, mb: 0.5 }}
  >
    <Mark color={g.color} suite={g.suite} size={14} />
    <Typography variant="subtitle1" sx={{ flex: 1, fontWeight: 600 }}>
      {g.name}
    </Typography>
    <Chip size="small" label={count} />
  </Stack>
)

const StoreHead = ({ s, count }: { s: HealthStore; count: number }) => (
  <Stack direction="row" spacing={1} alignItems="center" sx={{ pt: 1 }}>
    <Mark color={s.color || GREY} suite={s.suite} />
    <Typography variant="subtitle2" sx={{ flex: 1 }}>
      {s.title}
    </Typography>
    <Typography variant="caption" color="text.secondary">
      {count}
    </Typography>
  </Stack>
)

const useReport = (
  app: string,
  only: string[],
  people = false
): { h: Health | null; wait: ReactNode } => {
  const t = useT()
  const lite = useHealth(app, only)
  const full = useHealthPeople(app, only, people)
  const { data, error } = people ? full : lite
  const wait = !app ? (
    <Alert severity="info">{t('know.company.pick')}</Alert>
  ) : error ? (
    <Alert severity="error">{error}</Alert>
  ) : !data ? (
    <LoadingState />
  ) : null
  return { h: data, wait }
}

/** Every data document, group by group and store by store. A click opens it on a page of its own. */
export const DataBrowser = ({ app, only }: { app: string; only: string[] }) => {
  const t = useT()
  const open = useOpen()
  const { h, wait } = useReport(app, only)
  const [find, setFind] = useState('')
  if (wait || !h) return <>{wait}</>
  const cited = new Map(h.data.map((d) => [d.id, d.citedBy]))
  const docs = h.network.nodes.filter(
    (n) => n.kind === 'data' && n.title.toLowerCase().includes(find.toLowerCase())
  )
  const groups = groupsOf(h.stores)
  const rows = cut(
    groups.flatMap((g) => g.stores),
    docs
  )
  return (
    <Stack sx={{ py: 1 }}>
      <Typography variant="body2" color="text.secondary">
        {t('know.data.note2')}
      </Typography>
      <TextField
        size="small"
        label={t('know.find')}
        value={find}
        onChange={(e) => setFind(e.target.value)}
        sx={{ my: 1, maxWidth: 360 }}
      />
      {groups.map((g) => {
        const total = g.stores.reduce((n, s) => n + (rows.get(s.id)?.all ?? 0), 0)
        return total || !find ? (
          <Box key={g.name}>
            <GroupHead g={g} count={total} />
            {g.stores.map((s) => {
              const { mine = [], all = 0 } = rows.get(s.id) ?? {}
              return all || !find ? (
                <Box key={s.id}>
                  <StoreHead s={s} count={all} />
                  {mine.map((d) => (
                    <Row key={d.id} onClick={() => open(d.id, 'data')}>
                      <Mark {...markOf(d.look, s)} size={8} />
                      <Typography variant="body2" sx={{ flex: 1 }} noWrap>
                        {d.title}
                      </Typography>
                      {d.keeper && (
                        <Typography variant="caption" color="text.secondary" noWrap>
                          {d.keeper}
                        </Typography>
                      )}
                      {!d.checked && (
                        <Tooltip title={t('know.doc.uncheckedHelp')}>
                          <Chip
                            size="small"
                            color="warning"
                            variant="outlined"
                            label={t('know.doc.unchecked')}
                          />
                        </Tooltip>
                      )}
                      <Typography
                        variant="caption"
                        color="text.secondary"
                      >{`${d.chars.toLocaleString()} ${t('know.chars')}`}</Typography>
                      <Tooltip title={t('know.data.cited')}>
                        <Chip size="small" variant="outlined" label={cited.get(d.id) ?? 0} />
                      </Tooltip>
                      <StatusChip status={d.status} />
                    </Row>
                  ))}
                </Box>
              ) : null
            })}
          </Box>
        ) : null
      })}
    </Stack>
  )
}

/** The knowledge made from the data, a tab for the common stores and one for each app's own. Each document is short-term, normal or deep; a click opens it with its map. */
export const KnowledgeBrowser = ({ app, only }: { app: string; only: string[] }) => {
  const t = useT()
  const open = useOpen()
  const { h, wait } = useReport(app, only)
  const [group, setGroup] = useState('')
  const [tier, setTier] = useState<Tier | ''>('')
  const [find, setFind] = useState('')
  if (wait || !h) return <>{wait}</>
  const groups = groupsOf(h.stores)
  const g = groups.find((x) => x.name === group) ?? groups[0]
  if (!g) return <Alert severity="info">{t('know.none.yet')}</Alert>
  const recent = recentOf(h)
  const all = h.network.nodes.filter(
    (n) => (n.kind === 'common' || n.kind === 'private') && g.stores.some((s) => s.id === n.store)
  )
  const docs = all.filter(
    (n) =>
      (!tier || tierOf(n, recent) === tier) && n.title.toLowerCase().includes(find.toLowerCase())
  )
  const count = (x: Tier) => all.filter((n) => tierOf(n, recent) === x).length
  const rows = cut(g.stores, docs)
  return (
    <Stack sx={{ py: 1 }}>
      <Tabs
        value={g.name}
        variant="scrollable"
        onChange={(_, v) => setGroup(v)}
        TabIndicatorProps={{ style: { backgroundColor: g.color } }}
      >
        {groups.map((x) => (
          <Tab
            key={x.name}
            value={x.name}
            label={
              <Stack direction="row" spacing={1} alignItems="center">
                <Mark color={x.color} suite={x.suite} />
                <span>{`${x.name === 'Common' ? t('know.reach.common') : x.name} (${x.stores.length})`}</span>
              </Stack>
            }
          />
        ))}
      </Tabs>
      <Typography variant="body2" color="text.secondary" sx={{ pt: 1 }}>
        {t(g.name === 'Common' ? 'know.reach.commonHelp' : 'know.reach.specificHelp')}
      </Typography>
      <Stack
        direction="row"
        spacing={1}
        alignItems="center"
        sx={{ py: 1 }}
        flexWrap="wrap"
        useFlexGap
      >
        {(['short', 'normal', 'deep'] as Tier[]).map((x) => (
          <Tooltip key={x} title={t(`know.tier.${x}Help`)}>
            <Chip
              color={TIER_COLOR[x]}
              variant={tier === x ? 'filled' : 'outlined'}
              icon={<Glyph kind={TIER_SHAPE[x]} />}
              label={`${t(`know.tier.${x}`)} · ${count(x)}`}
              onClick={() => setTier(tier === x ? '' : x)}
            />
          </Tooltip>
        ))}
        <TextField
          size="small"
          label={t('know.find')}
          value={find}
          onChange={(e) => setFind(e.target.value)}
        />
      </Stack>
      {g.stores.map((s) => {
        const { mine = [], all: n = 0 } = rows.get(s.id) ?? {}
        return (
          <Box key={s.id}>
            <StoreHead s={s} count={n} />
            {mine.length === 0 && (
              <Typography variant="caption" color="text.secondary" sx={{ pl: 2.5 }}>
                {t('know.none.yet')}
              </Typography>
            )}
            {mine.map((d) => (
              <Row key={d.id} onClick={() => open(d.id, 'knowledge')}>
                <Mark {...markOf(d.look, s)} size={8} />
                <Glyph kind={TIER_SHAPE[tierOf(d, recent)]} color={s.color || GREY} />
                <Typography variant="body2" sx={{ flex: 1 }} noWrap>
                  {d.title}
                </Typography>
                <Chip
                  size="small"
                  color={TIER_COLOR[tierOf(d, recent)]}
                  variant="outlined"
                  label={t(`know.tier.${tierOf(d, recent)}`)}
                />
                <StatusChip status={d.status} />
              </Row>
            ))}
          </Box>
        )
      })}
      <Legend />
    </Stack>
  )
}

type Memory = 'short' | 'long' | 'own'
const MEM_SHAPE: Record<Memory, Shape> = { short: 'diamond', long: 'star', own: 'circle' }

/** What each employee holds: what they read lately (short-term), their memory (long-term digest) and the knowledge they wrote for themselves, coloured by the store it sits in. */
export const MemoryBrowser = ({ app, only }: { app: string; only: string[] }) => {
  const t = useT()
  const open = useOpen()
  const { h, wait } = useReport(app, only, true)
  const [kind, setKind] = useState<Memory>('short')
  const [find, setFind] = useState('')
  const [who, setWho] = useState('')
  if (wait || !h) return <>{wait}</>
  const nodes = h.network.nodes
  const idsOf = (p: HealthPerson, k: Memory): string[] =>
    k === 'short'
      ? p.shortTerm.filter((x) => x.exists).map((x) => x.path.replace(/^company\//, ''))
      : nodes
          .filter((n) => n.kind === (k === 'long' ? 'memory' : 'own') && n.owner === p.id)
          .map((n) => n.id)
  const has = (p: HealthPerson, k: Memory) =>
    k === 'short' ? p.recent > 0 : k === 'long' ? p.memory : p.own > 0
  // An app's menu shows its own people: those of the apps whose stores are shown (a menu of only common stores shows everyone).
  const shownApps = new Set(
    h.stores
      .filter((x) => x.group && x.group !== 'Common')
      .map((x) => x.group.toLowerCase().replace(/[^a-z0-9]/g, ''))
  )
  const ours = shownApps.size
    ? h.people.filter((p) => shownApps.has(p.app.toLowerCase().replace(/[^a-z0-9]/g, '')))
    : h.people
  const people = ours.filter(
    (p) =>
      has(p, kind) && `${p.name} ${p.role} ${p.division}`.toLowerCase().includes(find.toLowerCase())
  )
  const person = ours.find((p) => p.id === who)
  const titleOf = (id: string) => nodes.find((n) => n.id === id)?.title ?? id.split('/').pop() ?? id
  return (
    <Stack sx={{ py: 1 }}>
      <Tabs value={kind} onChange={(_, v) => setKind(v)}>
        {(['short', 'long', 'own'] as Memory[]).map((k) => (
          <Tab
            key={k}
            value={k}
            label={
              <Stack direction="row" spacing={1} alignItems="center">
                <Glyph kind={MEM_SHAPE[k]} />
                <span>{`${t(`know.mem.${k}`)} (${ours.filter((p) => has(p, k)).length})`}</span>
              </Stack>
            }
          />
        ))}
      </Tabs>
      <Typography variant="body2" color="text.secondary" sx={{ pt: 1 }}>
        {t(`know.mem.${kind}Help`)}
      </Typography>
      <Stack direction={{ xs: 'column', lg: 'row' }} spacing={2} sx={{ pt: 1 }}>
        <Stack
          spacing={0.5}
          sx={{ width: { lg: 440 }, flexShrink: 0, maxHeight: 700, overflow: 'auto' }}
        >
          <TextField
            size="small"
            label={t('know.find')}
            value={find}
            onChange={(e) => setFind(e.target.value)}
          />
          {people.length === 0 && (
            <Typography variant="caption" color="text.secondary">
              {t('know.none.yet')}
            </Typography>
          )}
          {people.slice(0, SHOWN).map((p) => (
            <Row key={p.id} onClick={() => setWho(p.id)}>
              <Mark color={p.color} suite={p.suite} ring={p.divisionLook} />
              <Stack
                sx={{
                  flex: 1,
                  minWidth: 0,
                  bgcolor: who === p.id ? 'action.selected' : undefined,
                  borderRadius: 1,
                  px: 0.5
                }}
              >
                <Typography variant="body2" noWrap>
                  {p.name}
                </Typography>
                <Typography
                  variant="caption"
                  color="text.secondary"
                  noWrap
                >{`${p.role} · ${p.division}`}</Typography>
              </Stack>
              <Chip
                size="small"
                variant="outlined"
                label={kind === 'short' ? p.recent : kind === 'own' ? p.own : 1}
              />
              <StatusChip status={p.status} />
            </Row>
          ))}
          {people.length > SHOWN && (
            <Typography
              variant="caption"
              color="text.secondary"
            >{`${t('know.more')} ${people.length - SHOWN}`}</Typography>
          )}
        </Stack>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          {person ? (
            <Stack spacing={1}>
              <Typography variant="h6">{`${person.name} · ${person.role}`}</Typography>
              {idsOf(person, kind).length === 0 && (
                <Typography variant="caption" color="text.secondary">
                  {t('know.none.yet')}
                </Typography>
              )}
              {idsOf(person, kind).map((id) => (
                <Row key={id} onClick={() => open(id, 'memory')}>
                  <Glyph kind={MEM_SHAPE[kind]} color={colorOf(h, id.split('/')[0])} />
                  <Typography variant="body2" sx={{ flex: 1 }} noWrap>
                    {titleOf(id)}
                  </Typography>
                  <Typography variant="caption" color="text.secondary">
                    {h.stores.find((s) => s.id === id.split('/')[0])?.title}
                  </Typography>
                </Row>
              ))}
            </Stack>
          ) : (
            <Typography color="text.secondary">{t('know.pick.person')}</Typography>
          )}
          <Legend />
        </Box>
      </Stack>
    </Stack>
  )
}

/** The stores in their groups, each with its documents and health. A list to read: nothing opens from it. */
export const StoreStatus = ({ app, only }: { app: string; only: string[] }) => {
  const t = useT()
  const { h, wait } = useReport(app, only)
  if (wait || !h) return <>{wait}</>
  return (
    <Box sx={{ py: 1, overflow: 'auto' }}>
      {groupsOf(h.stores).map((g) => (
        <Box key={g.name} sx={{ mb: 2 }}>
          <GroupHead g={g} count={g.stores.length} />
          <Table size="small">
            <TableHead>
              <TableRow>
                {[
                  'store',
                  'state',
                  'data',
                  'knowledge',
                  'unchecked',
                  'individual',
                  'dataAge',
                  'knowledgeAge',
                  'health'
                ].map((k) => (
                  <TableCell key={k}>{t(`know.st.${k}`)}</TableCell>
                ))}
              </TableRow>
            </TableHead>
            <TableBody>
              {g.stores.map((s) => {
                const st = s.archived
                  ? 'archived'
                  : s.counts.common + s.counts.private > 0
                    ? 'up'
                    : s.counts.data > 0
                      ? 'data'
                      : 'empty'
                const col = {
                  up: 'success',
                  data: 'warning',
                  empty: 'error',
                  archived: 'default'
                } as const
                return (
                  <TableRow key={s.id}>
                    <TableCell>
                      <Stack direction="row" spacing={1} alignItems="center">
                        <Mark color={s.color || GREY} suite={s.suite} />
                        <span>{s.title}</span>
                      </Stack>
                    </TableCell>
                    <TableCell>
                      <Tooltip title={t(`know.state.${st}Help`)}>
                        <Chip size="small" color={col[st]} label={t(`know.state.${st}`)} />
                      </Tooltip>
                    </TableCell>
                    <TableCell>{s.counts.data}</TableCell>
                    <TableCell>{s.counts.common + s.counts.private}</TableCell>
                    <TableCell>{s.unchecked}</TableCell>
                    <TableCell>{s.counts.individual}</TableCell>
                    <TableCell>{s.dataAge === null ? '—' : `${s.dataAge}d`}</TableCell>
                    <TableCell>{s.knowledgeAge === null ? '—' : `${s.knowledgeAge}d`}</TableCell>
                    <TableCell>
                      <StatusChip status={s.status} />
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </Box>
      ))}
    </Box>
  )
}
