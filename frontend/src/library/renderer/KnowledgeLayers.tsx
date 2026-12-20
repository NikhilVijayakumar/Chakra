// The layers knowledge is made in, each from the one before: the catalogue (from Samanvaya), common knowledge, app knowledge, then employees and memory. A layer opens when the one before it is complete.
// Nothing here shows an old document store: only stories about a node of the graph count.
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  LinearProgress,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Typography
} from '@mui/material'
import { LoadingState } from '@nikhilvijayakumar/prati'
import { useState } from 'react'
import { JobBar, useJob, type Job, type JobStep } from './KnowledgeJob'
import { op, refreshKnowledge, useLoad, useT } from './knowledgeKit'

interface Story {
  id: string
  status: string
  done: number
  total: number
  note: string
}
interface Target {
  node: string
  title: string
  app: string
  nodeKind: string
  kind: string
  store: string
  story: Story | null
}
interface Layer {
  id: string
  open: boolean
  complete: boolean
  targets: Target[]
  made?: number
  live?: number
  failed?: number
  built?: boolean
  total?: number
  counts?: Record<string, number>
  people?: number
}

const LayerCard = ({ n, layer, company, job, start }: { n: number; layer: Layer; company: string; job: Job | null; start: (label: string, steps: JobStep[]) => Promise<string> }) => {
  const t = useT()
  const [local, setBusy] = useState('')
  const busy = local || (job?.state === 'running' ? 'job' : '')
  const [note, setNote] = useState('')
  const [show, setShow] = useState(false)
  const left = layer.targets.filter((x) => !x.story)
  const done = layer.live ?? 0
  const unfinished = layer.targets.length - done
  const run = async (what: string, work: () => Promise<string>) => {
    setBusy(what)
    setNote('')
    setNote(await work())
    setBusy('')
    refreshKnowledge()
  }
  /** One action: the stories that are missing are made and every story that has not finished is run, in the background of the app (main/knowledgeJobs.ts). Only a finished story counts. */
  const makeAndRun = async (): Promise<string> => {
    const steps: JobStep[] = [
      ...layer.targets.filter((x) => x.story && x.story.status !== 'live').map((x) => ({ title: x.title, runId: x.story!.id })),
      ...left.map((x) => ({ title: x.title, start: { command: 'start' as const, payload: { store: x.store, kind: x.kind, node: x.node, title: x.title.slice(0, 80) } } }))
    ]
    return steps.length ? start(`${t('know.layer.make')}: ${t(`know.layer.${layer.id}`)}`, steps) : ''
  }
  const status = layer.complete ? 'done' : layer.open ? 'open' : 'locked'
  return (
    <Card variant="outlined" sx={{ opacity: layer.open ? 1 : 0.65 }}>
      <CardContent>
        <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 0.5 }}>
          <Typography variant="h6">{`${n}. ${t(`know.layer.${layer.id}`)}`}</Typography>
          <Chip
            size="small"
            color={layer.complete ? 'success' : layer.open ? 'primary' : 'default'}
            label={t(`know.layer.${status}`)}
          />
        </Stack>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
          {t(`know.layer.${layer.id}.about`)}
        </Typography>
        {layer.id === 'catalogue' && (
          <Stack spacing={1}>
            <Stack direction="row" spacing={0.5} flexWrap="wrap" useFlexGap>
              {Object.entries(layer.counts ?? {}).map(([k, v]) => (
                <Chip key={k} size="small" variant="outlined" label={`${k} ${v}`} />
              ))}
            </Stack>
            <Box>
              <Button
                size="small"
                variant="outlined"
                disabled={Boolean(busy)}
                onClick={() =>
                  void run('build', async () =>
                    (await op('knowledge.graphBuild', { company })).isError
                      ? t('know.layer.failed')
                      : ''
                  )
                }
              >
                {t(layer.built ? 'know.layer.rebuild' : 'know.layer.build')}
              </Button>
            </Box>
          </Stack>
        )}
        {(layer.id === 'common' || layer.id === 'private') && (
          <Stack spacing={1}>
            {!layer.open && <Alert severity="info">{t('know.layer.locked.why')}</Alert>}
            {layer.open && layer.targets.length === 0 && (
              <Alert severity="info">{t('know.layer.empty')}</Alert>
            )}
            {layer.targets.length > 0 && (
              <>
                <LinearProgress variant="determinate" value={(100 * done) / layer.targets.length} />
                <Typography variant="caption">{`${done} / ${layer.targets.length} ${t('know.layer.finished')} · ${layer.made ?? 0} ${t('know.layer.made')}${layer.failed ? ` · ${layer.failed} ${t('know.layer.failedcount')}` : ''}`}</Typography>
                <Stack direction="row" spacing={1}>
                  <Button
                    size="small"
                    variant="contained"
                    disabled={!layer.open || Boolean(busy) || unfinished === 0}
                    onClick={() => void run('make', makeAndRun)}
                  >
                    {`${t('know.layer.make')} (${unfinished})`}
                  </Button>
                  <Button size="small" onClick={() => setShow((x) => !x)}>
                    {t(show ? 'know.layer.hide' : 'know.layer.show')}
                  </Button>
                </Stack>
                {show && (
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>{t('know.layer.col.about')}</TableCell>
                        <TableCell>{t('know.layer.col.app')}</TableCell>
                        <TableCell>{t('know.layer.col.story')}</TableCell>
                        <TableCell />
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {layer.targets.map((x) => (
                        <TableRow key={x.node}>
                          <TableCell>{x.title}</TableCell>
                          <TableCell>{x.app}</TableCell>
                          <TableCell>
                            {x.story
                              ? `${x.story.status} ${x.story.done}/${x.story.total}`
                              : t('know.layer.none')}
                          </TableCell>
                          <TableCell>
                            {x.story && x.story.status !== 'live' && (
                              <Button
                                size="small"
                                disabled={Boolean(busy)}
                                onClick={() => void run(x.story!.id, () => start(x.title, [{ title: x.title, runId: x.story!.id }]))}
                              >
                                {t('know.layer.run')}
                              </Button>
                            )}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </>
            )}
          </Stack>
        )}
        {layer.id === 'employees' && (
          <Typography variant="body2">{`${layer.people ?? 0} ${t('know.layer.people')}${layer.open ? '' : ` ${t('know.layer.locked.why')}`}`}</Typography>
        )}
        {local && <LinearProgress sx={{ mt: 1 }} />}
        {note && (
          <Alert severity="warning" sx={{ mt: 1 }}>
            {note}
          </Alert>
        )}
      </CardContent>
    </Card>
  )
}

/** The four layers of a company's knowledge, in the order they are made. */
export const KnowledgeLayers = ({ app }: { app: string }) => {
  const t = useT()
  const { job, start, stop } = useJob()
  const { data, error } = useLoad<{ layers: Layer[] }>('knowledge.layers', { company: app }, !!app)
  if (!app) return <Alert severity="info">{t('know.company.pick')}</Alert>
  if (error) return <Alert severity="error">{error}</Alert>
  if (!data) return <LoadingState />
  return (
    <Stack spacing={2}>
      <JobBar job={job} stop={stop} />
      {data.layers.map((l, i) => (
        <LayerCard key={l.id} n={i + 1} layer={l} company={app} job={job} start={start} />
      ))}
    </Stack>
  )
}
