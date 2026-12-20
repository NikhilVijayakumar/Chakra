// The audit of the knowledge graph, in the Analysis tab: start it, see where it is, and read what it found, what it rewrote and whether the rewrite held. The audit is a story of the company's knowledge
// project in Yojana (who did what and when is kept there); this shows its result: the graph's numbers before and after, and for each node what was found, the audit's note, the verdict, and what was there first.
import { Alert, Box, Button, Card, CardContent, Chip, Link, Stack, Typography } from '@mui/material'
import { useState } from 'react'
import { JobBar, useJob } from './KnowledgeJob'
import { op, useLoad, useT } from './knowledgeKit'

interface NodeResult {
  title: string
  state: string
  result: string
  note: string
  override: string
  verify?: string
}
interface Audit {
  run: string
  story: string
  project: string
  at: string
  scope: string
  harness: string
  model: string
  before: Record<string, number>
  after: Record<string, number>
  nodes: Record<string, NodeResult>
}
interface Status {
  audit: Audit | null
  open: { id: string; status: string; note: string; story_id: string } | null
}
interface Versions {
  now: string
  before: { file: string; at: string; text: string }[]
}

const COUNTS = ['orphans', 'unconnected', 'brokenLinks', 'emptyIndexes', 'noExplanation', 'wideIndexes', 'noOwner']
const COLOR: Record<string, 'success' | 'warning' | 'error' | 'default'> = { ok: 'success', fixed: 'success', failed: 'error', weak: 'warning', bad: 'error' }

const Change = ({ company, id }: { company: string; id: string }) => {
  const t = useT()
  const [v, setV] = useState<Versions | null>(null)
  if (!v)
    return (
      <Button size="small" onClick={() => void op<Versions>('knowledge.graphVersions', { company, id }).then((r) => r.data && setV(r.data))}>
        {t('know.audit2.versions')}
      </Button>
    )
  return (
    <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 1, width: '100%' }}>
      <Box>
        <Typography variant="caption">{`${t('know.audit2.first')}${v.before.length > 1 ? ` (${v.before.length} ${t('know.audit2.older')})` : ''}`}</Typography>
        <Box component="pre" sx={{ m: 0, p: 1, bgcolor: 'action.hover', fontSize: 12, whiteSpace: 'pre-wrap', maxHeight: 260, overflow: 'auto' }}>
          {v.before[v.before.length - 1]?.text ?? t('know.audit2.nothing')}
        </Box>
      </Box>
      <Box>
        <Typography variant="caption">{t('know.audit2.now')}</Typography>
        <Box component="pre" sx={{ m: 0, p: 1, bgcolor: 'action.hover', fontSize: 12, whiteSpace: 'pre-wrap', maxHeight: 260, overflow: 'auto' }}>
          {v.now}
        </Box>
      </Box>
    </Box>
  )
}

/** Start the audit and read the last one. */
export const AuditPanel = ({ company, onOpen }: { company: string; onOpen: (id: string) => void }) => {
  const t = useT()
  const { job, start, stop } = useJob()
  const { data, error } = useLoad<Status>('knowledge.graphAuditStatus', { company })
  const [note, setNote] = useState('')
  const running = job?.state === 'running'
  const a = data?.audit
  const max = Math.max(1, ...COUNTS.flatMap((k) => [a?.before[k] ?? 0, a?.after[k] ?? 0]))
  const results = Object.entries(a?.nodes ?? {})
  const tally = (r: string) => results.filter(([, x]) => x.result === r).length
  return (
    <Card variant="outlined">
      <CardContent>
        <Stack spacing={1}>
          <Stack direction="row" spacing={1} alignItems="center">
            <Typography variant="h6" sx={{ flex: 1 }}>
              {t('know.audit2.title')}
            </Typography>
            <Button variant="contained" size="small" disabled={running} onClick={() => void start(t('know.audit2.title'), [{ title: t('know.audit2.title'), start: { command: 'graph-audit-start', payload: { company } } }]).then(setNote)}>
              {data?.open ? t('know.audit2.continue') : t('know.audit2.run')}
            </Button>
          </Stack>
          <Typography variant="body2" color="text.secondary">
            {t('know.audit2.about')}
          </Typography>
          {error && <Alert severity="error">{error}</Alert>}
          {note && <Alert severity="warning">{note}</Alert>}
          <JobBar job={job} stop={stop} />
          {data?.open && !running && <Alert severity="info">{`${t('know.audit2.open')}: ${data.open.status}${data.open.note ? ` (${data.open.note})` : ''}`}</Alert>}
          {!a && !data?.open && <Alert severity="info">{t('know.audit2.none')}</Alert>}
          {a && (
            <>
              <Typography variant="caption" color="text.secondary">
                {`${a.at} · ${a.harness || '—'} / ${a.model || '—'} · ${t('know.audit2.story')} ${a.story} (${t('know.audit2.in')} ${a.project})`}
              </Typography>
              <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
                {['ok', 'fixed', 'failed', 'weak', 'bad'].map((r) => (
                  <Chip key={r} color={COLOR[r]} variant={tally(r) ? 'filled' : 'outlined'} label={`${t(`know.audit2.${r}`)} ${tally(r)}`} />
                ))}
              </Stack>
              <Box sx={{ display: 'grid', gridTemplateColumns: 'max-content 1fr 60px', columnGap: 1.5, rowGap: 0.5, alignItems: 'center' }}>
                <span />
                <Typography variant="caption">{t('know.audit2.beforeAfter')}</Typography>
                <span />
                {COUNTS.map((k) => (
                  <Box key={k} sx={{ display: 'contents' }}>
                    <Typography variant="body2">{k}</Typography>
                    <Box>
                      <Box sx={{ height: 6, width: `${(100 * (a.before[k] ?? 0)) / max}%`, bgcolor: 'text.disabled', borderRadius: 1, mb: '2px' }} />
                      <Box sx={{ height: 6, width: `${(100 * (a.after[k] ?? 0)) / max}%`, bgcolor: (a.after[k] ?? 0) <= (a.before[k] ?? 0) ? 'success.main' : 'error.main', borderRadius: 1 }} />
                    </Box>
                    <Typography variant="body2">{`${a.before[k] ?? 0} → ${a.after[k] ?? 0}`}</Typography>
                  </Box>
                ))}
              </Box>
              <Stack spacing={1}>
                {results
                  .sort(([, x], [, y]) => Number(y.result === 'failed') - Number(x.result === 'failed') || Number(y.result === 'ok') * -1 + Number(x.result === 'ok'))
                  .map(([id, x]) => (
                    <Stack key={id} spacing={0.5} sx={{ p: 1, border: 1, borderColor: 'divider', borderRadius: 1 }}>
                      <Stack direction="row" spacing={1} alignItems="center">
                        <Chip size="small" color={COLOR[x.result] ?? 'default'} label={t(`know.audit2.${x.result}`)} />
                        <Link component="button" onClick={() => onOpen(id)}>
                          {x.title}
                        </Link>
                      </Stack>
                      <Typography variant="body2">{x.note}</Typography>
                      {x.verify && <Typography variant="caption" color="text.secondary">{`${t('know.audit2.verify')}: ${x.verify}`}</Typography>}
                      {x.override && <Change company={company} id={id} />}
                    </Stack>
                  ))}
              </Stack>
            </>
          )}
        </Stack>
      </CardContent>
    </Card>
  )
}
