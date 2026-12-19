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

const LayerCard = ({ n, layer, company }: { n: number; layer: Layer; company: string }) => {
  const t = useT()
  const [busy, setBusy] = useState('')
  const [note, setNote] = useState('')
  const [show, setShow] = useState(false)
  const [step, setStep] = useState('')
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
  /** A story takes minutes but a call is cut off after half a minute: keep asking until the story stops (live, stopped or failed), or nothing has finished for a quarter of an hour. */
  const follow = async (id: string): Promise<void> => {
    let seen = -1
    let idle = 0
    for (let i = 0; i < 450 && idle < 112; i++) {
      await new Promise((r) => setTimeout(r, 8000))
      const r = await op<{ layers: Layer[] }>('knowledge.layers', { company })
      refreshKnowledge()
      const story = r.data?.layers.flatMap((l) => l.targets).find((x) => x.story?.id === id)?.story
      if (!story || !['ready', 'running'].includes(story.status)) return
      idle = story.done === seen ? idle + 1 : 0
      seen = story.done
    }
  }
  /** One action: make the stories that are missing, then run every story that has not finished. Only a finished story counts. */
  const makeAndRun = async (): Promise<string> => {
    const failed: string[] = []
    const ids: string[] = layer.targets.filter((x) => x.story && x.story.status !== 'live').map((x) => x.story!.id)
    for (const [i, x] of left.entries()) {
      setStep(`${t('know.layer.making')} ${i + 1} / ${left.length}: ${x.title}`)
      const r = await op('knowledge.start', {
        store: x.store,
        kind: x.kind,
        node: x.node,
        title: x.title.slice(0, 80)
      })
      if (r.isError) failed.push(`${x.title}: ${r.statusMessage}`)
      else {
        const id = (r.data as { run?: { id?: string } } | undefined)?.run?.id
        if (id) ids.push(id)
      }
      refreshKnowledge() // the counts above rise as each story is made
    }
    for (const [i, id] of ids.entries()) {
      const x = layer.targets.find((y) => y.story?.id === id)
      setStep(`${t('know.layer.running')} ${i + 1} / ${ids.length}${x ? `: ${x.title}` : ''}`)
      const r = await op('knowledge.flowRun', { runId: id })
      if (r.isError) {
        if (/in time/i.test(r.statusMessage ?? '')) await follow(id)
        else failed.push(`${x?.title ?? id}: ${r.statusMessage}`)
      }
      refreshKnowledge()
    }
    setStep('')
    return failed.join('; ')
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
                                onClick={() =>
                                  void run(x.story!.id, async () => {
                                    const r = await op('knowledge.flowRun', { runId: x.story!.id })
                                    if (!r.isError) return ''
                                    if (!/in time/i.test(r.statusMessage ?? ''))
                                      return t('know.layer.failed')
                                    await follow(x.story!.id) // the call was cut off, the story is still being made
                                    return ''
                                  })
                                }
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
        {busy && <LinearProgress sx={{ mt: 1 }} />}
        {busy && step && <Typography variant="caption">{step}</Typography>}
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
  const { data, error } = useLoad<{ layers: Layer[] }>('knowledge.layers', { company: app }, !!app)
  if (!app) return <Alert severity="info">{t('know.company.pick')}</Alert>
  if (error) return <Alert severity="error">{error}</Alert>
  if (!data) return <LoadingState />
  return (
    <Stack spacing={2}>
      {data.layers.map((l, i) => (
        <LayerCard key={l.id} n={i + 1} layer={l} company={app} />
      ))}
    </Stack>
  )
}
