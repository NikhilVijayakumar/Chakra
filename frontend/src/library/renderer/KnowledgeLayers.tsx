import AccountTreeOutlined from '@mui/icons-material/AccountTreeOutlined'
import AltRouteOutlined from '@mui/icons-material/AltRouteOutlined'
import ArrowForwardRounded from '@mui/icons-material/ArrowForwardRounded'
import AutoStoriesOutlined from '@mui/icons-material/AutoStoriesOutlined'
import SearchRounded from '@mui/icons-material/SearchRounded'
import {
  Alert, Box, Button, Chip, InputAdornment, LinearProgress, Paper, Stack, Tab, Tabs, TextField, Typography
} from '@mui/material'
import { alpha } from '@mui/material/styles'
import { LoadingState } from '@nikhilvijayakumar/prati'
import { useState } from 'react'
import { JobBar, useJob, type JobStep } from './KnowledgeJob'
import { op, refreshKnowledge, useLoad, useT } from './knowledgeKit'

interface Story {
  id: string
  status: string
  phase?: string
  done: number
  total: number
  note: string
  storyId?: string
  migrationStory?: string
  migratedNodes?: number
  graphLive?: boolean
}
interface Target {
  node: string
  title: string
  app: string
  kind: string
  store: string
  story: Story | null
  legacy?: { runs: number; publishedNodes: number } | null
}
interface Layer {
  id: string
  open: boolean
  complete: boolean
  targets: Target[]
  live?: number
  total?: number
  counts?: Record<string, number>
  people?: number
}
interface Preview {
  targets: { node: string; kind: string; store: string; legacyRuns: string[]; publishedNodes: number; artifacts: number; writerArtifacts: number }[]
}

const STATES: Record<string, string> = {
  migration: 'Mapping legacy', planning: 'Planning', team: 'Team discussion', delivery: 'Delivery',
  'qa-plan': 'QA planning', qa: 'QA', complete: 'Complete'
}
const status = (target: Target): string => {
  const story = target.story
  if (!story) return target.legacy ? 'Legacy to map' : 'Ready to start'
  if (story.status === 'stopped' || story.status === 'failed') return 'Needs attention'
  if (story.status === 'live') return 'Complete'
  return STATES[story.phase ?? ''] ?? 'In progress'
}
const queued = (target: Target): boolean => target.story?.status !== 'live'
const asStep = (target: Target): JobStep => target.story ? { title: target.title, runId: target.story.id } : {
  title: target.title,
  start: { command: 'start', payload: { store: target.store, kind: target.kind, node: target.node, title: target.title.slice(0, 80) } }
}

const Metric = ({ value, label }: { value: number; label: string }) => (
  <Box sx={{ minWidth: 0, p: { xs: 1.5, md: 2 }, borderTop: 1, borderColor: 'divider' }}>
    <Typography variant="h5" fontWeight={720} sx={{ fontVariantNumeric: 'tabular-nums' }}>{value}</Typography>
    <Typography variant="caption" color="text.secondary">{label}</Typography>
  </Box>
)

export const KnowledgeLayers = ({ app }: { app: string }) => {
  const t = useT()
  const { job, start, stop } = useJob()
  const { data, error } = useLoad<{ layers: Layer[]; dispatcher?: boolean }>('knowledge.layers', { company: app }, !!app)
  const [tab, setTab] = useState('common')
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const [shown, setShown] = useState(20)
  const [starting, setStarting] = useState(false)
  const [notice, setNotice] = useState('')
  const [review, setReview] = useState(false)
  const legacy = useLoad<Preview>('knowledge.legacyPreview', { company: app }, !!app && review)
  if (!app) return <Alert severity="info">{t('know.company.pick')}</Alert>
  if (error) return <Alert severity="error">{error}</Alert>
  if (!data) return <LoadingState />

  const catalogue = data.layers.find((layer) => layer.id === 'catalogue')
  const layer = data.layers.find((item) => item.id === tab)
  if (!layer) return <Alert severity="info">No knowledge layers are available.</Alert>
  const targets = layer.targets
  const live = layer.live ?? 0
  const outstanding = targets.filter(queued)
  const toMap = outstanding.filter((target) => target.legacy && !target.story).length
  const attention = outstanding.filter((target) => status(target) === 'Needs attention').length
  const matching = targets.filter((target) => `${target.title} ${target.app}`.toLocaleLowerCase().includes(query.toLocaleLowerCase().trim()) && (
    filter === 'all' || (filter === 'legacy' && target.legacy && !target.story) || (filter === 'active' && !!target.story && queued(target)) ||
    (filter === 'published' && (target.story?.graphLive || (target.story?.migratedNodes ?? 0) > 0 || target.story?.status === 'live'))
  ))
  const busy = starting || job?.state === 'running'
  const migrationByTarget = new Map((legacy.data?.targets ?? []).map((r) => [`${r.kind}:${r.store}:${r.node}`, r]))
  const launch = async (label: string, work: Target[]) => {
    setStarting(true)
    setNotice('')
    try {
      setNotice(await start(label, work.map(asStep)))
    } finally {
      setStarting(false)
      refreshKnowledge()
    }
  }
  const build = async () => {
    setStarting(true)
    setNotice('')
    try {
      const response = await op('knowledge.graphBuild', { company: app })
      if (response.isError) setNotice(response.statusMessage)
    } finally {
      setStarting(false)
      refreshKnowledge()
    }
  }

  return (
    <Stack spacing={2.25}>
      <Paper variant="outlined" sx={(theme) => ({ overflow: 'hidden', borderRadius: 3,
        background: `radial-gradient(ellipse at 98% 0%, ${alpha(theme.palette.primary.main, 0.18)}, transparent 58%), ${theme.palette.background.paper}` })}>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2} alignItems={{ sm: 'center' }} justifyContent="space-between" sx={{ p: { xs: 2, md: 3 } }}>
          <Stack direction="row" spacing={1.5} alignItems="center">
            <Box sx={(theme) => ({ color: 'primary.main', bgcolor: alpha(theme.palette.primary.main, 0.12), borderRadius: 2, p: 1.25, display: 'flex' })}><AutoStoriesOutlined /></Box>
            <Box>
              <Typography variant="h5" component="h2" fontWeight={730}>Knowledge delivery</Typography>
              <Typography variant="body2" color="text.secondary">Map earlier work, publish knowledge, and follow the linked Yojana stories.</Typography>
            </Box>
          </Stack>
          <Button variant="outlined" startIcon={<AccountTreeOutlined />} disabled={busy} onClick={() => void build()}>
            {catalogue?.total ? 'Refresh catalogue' : 'Build catalogue'}
          </Button>
        </Stack>
        <Tabs value={tab} onChange={(_, value: string) => { setTab(value); setFilter('all'); setShown(20) }} variant="scrollable"
          scrollButtons="auto" sx={{ px: { xs: 0.5, sm: 2 }, borderBottom: 1, borderColor: 'divider' }}>
          <Tab value="common" label="Common knowledge" />
          <Tab value="private" label="App knowledge" />
          <Tab value="catalogue" label="Catalogue" />
          <Tab value="employees" label="Employees and memory" />
        </Tabs>
        {(tab === 'common' || tab === 'private') && (
          <>
            <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr 1fr', sm: 'repeat(4, 1fr)' } }}>
              <Metric value={targets.length} label="Knowledge targets" />
              <Metric value={live} label="Published or mapped" />
              <Metric value={toMap} label="Legacy to map" />
              <Metric value={attention} label="Needs attention" />
            </Box>
            {targets.length > 0 && <LinearProgress variant="determinate" value={100 * live / targets.length} aria-label="Published or mapped coverage" />}
          </>
        )}
      </Paper>
      <JobBar job={job} stop={stop} />
      {notice && <Alert severity="error" onClose={() => setNotice('')}>{notice}</Alert>}
      {tab === 'catalogue' && <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
        {Object.entries(layer.counts ?? {}).map(([kind, count]) => <Chip key={kind} variant="outlined" label={`${kind} · ${count}`} />)}
      </Stack>}
      {tab === 'employees' && <Typography color="text.secondary">{layer.people ?? 0} employees in the catalogue. {layer.open ? 'Open an employee in the graph to inspect their knowledge and relationships.' : 'Complete app knowledge to open employee and memory work.'}</Typography>}
      {(tab === 'common' || tab === 'private') && (
        <Stack spacing={1.5}>
          {!layer.open && <Alert severity="info">{t('know.layer.locked.why')}</Alert>}
          {!data.dispatcher && <Alert severity="info">This company is using the original knowledge workflow. Configure the dispatcher to map legacy stories into the new workflow.</Alert>}
          <Stack direction={{ xs: 'column', md: 'row' }} spacing={1.25} alignItems={{ md: 'center' }}>
            <TextField size="small" label="Find a knowledge target" value={query} onChange={(e) => { setQuery(e.target.value); setShown(20) }}
              slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchRounded fontSize="small" /></InputAdornment> } }} />
            <Tabs value={filter} variant="scrollable" scrollButtons="auto" onChange={(_, value: string) => { setFilter(value); setShown(20) }} sx={{ flex: 1, minWidth: 0 }}>
              <Tab label="All" value="all" /><Tab label="Legacy" value="legacy" /><Tab label="In progress" value="active" /><Tab label="Published" value="published" />
            </Tabs>
            {data.dispatcher && <Button size="small" startIcon={<AltRouteOutlined />} onClick={() => setReview((open) => !open)}>{review ? 'Hide mapping' : 'Inspect mapping'}</Button>}
            <Button variant="contained" endIcon={<ArrowForwardRounded />} disabled={busy || !layer.open || !outstanding.length}
              onClick={() => void launch(toMap ? 'Map and deliver knowledge' : 'Deliver knowledge', outstanding)}>
              {toMap ? 'Migrate & run' : 'Run pending'} · {outstanding.length}
            </Button>
          </Stack>
          {review && (legacy.error ? <Alert severity="error">{legacy.error}</Alert> : !legacy.data ? <LinearProgress /> : (
            <Typography variant="body2" color="text.secondary">Legacy mapping preserves existing graph nodes and links completed artifact revisions. Unfinished work stays in Yojana as source history.</Typography>
          ))}
          {!matching.length && <Typography color="text.secondary">No targets match this view.</Typography>}
          {matching.length > 0 && <Paper variant="outlined" sx={{ borderRadius: 2.5, overflow: 'hidden' }}>
            {matching.slice(0, shown).map((target, index) => {
              const story = target.story
              const mapping = review ? migrationByTarget.get(`${target.kind}:${target.store}:${target.node}`) : undefined
              const stopped = status(target) === 'Needs attention'
              return (
                <Stack key={target.node} direction={{ xs: 'column', sm: 'row' }} spacing={1.25} alignItems={{ sm: 'center' }}
                  sx={{ px: 2, py: 1.5, borderTop: index ? 1 : 0, borderColor: 'divider', minWidth: 0 }}>
                  <Box sx={{ flex: 1, minWidth: 0 }}>
                    <Typography variant="subtitle2" fontWeight={700}>{target.title}</Typography>
                    <Typography variant="caption" color="text.secondary">
                      {[target.app, story?.storyId ? `Yojana ${story.storyId}` : '', story?.migrationStory ? `Mapping ${story.migrationStory}` : '', target.legacy ? `${target.legacy.runs} legacy runs` : ''].filter(Boolean).join(' · ')}
                    </Typography>
                    {mapping && <Typography variant="caption" display="block" color="text.secondary">
                      {`${mapping.publishedNodes} published nodes · ${mapping.writerArtifacts} writer artifacts · ${mapping.artifacts} saved revisions`}
                    </Typography>}
                    {stopped && story?.note && <Typography variant="caption" display="block" color="warning.main" sx={{ overflowWrap: 'anywhere' }}>{story.note}</Typography>}
                  </Box>
                  <Stack direction="row" spacing={0.75} useFlexGap flexWrap="wrap" alignItems="center">
                    {(story?.graphLive || (story?.migratedNodes ?? 0) > 0) && <Chip size="small" color="success" variant="outlined" label={story?.graphLive ? 'Graph live' : `${story?.migratedNodes} nodes mapped`} />}
                    <Chip size="small" color={stopped ? 'warning' : story?.status === 'live' ? 'success' : target.legacy && !story ? 'primary' : 'default'} label={status(target)} />
                    {!!story?.total && <Typography variant="caption" color="text.secondary">{story.done}/{story.total} tasks</Typography>}
                  </Stack>
                  {queued(target) && <Button size="small" disabled={busy || !layer.open} onClick={() => void launch(target.title, [target])}>
                    {story ? 'Resume' : target.legacy ? 'Migrate & run' : 'Start'}
                  </Button>}
                </Stack>
              )
            })}
          </Paper>}
          {matching.length > shown && <Button sx={{ alignSelf: 'center' }} onClick={() => setShown((count) => count + 20)}>Show more targets</Button>}
        </Stack>
      )}
    </Stack>
  )
}
