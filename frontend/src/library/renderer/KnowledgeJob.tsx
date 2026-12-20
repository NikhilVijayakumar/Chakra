// The knowledge job that runs in the background of the app (main/knowledgeJobs.ts): Make knowledge and Audit start it and go on; this shows how far it has got from any page and lets it be stopped.
import { Alert, Button, LinearProgress, Stack, Typography } from '@mui/material'
import { useEffect, useState } from 'react'
import { op, refreshKnowledge, useT } from './knowledgeKit'

export interface JobStep {
  title: string
  start?: { command: 'start' | 'graph-audit-start'; payload: Record<string, unknown> }
  runId?: string
}
export interface Job {
  id: string
  label: string
  state: 'running' | 'done' | 'stopped'
  total: number
  done: number
  current: string
  phase?: string
  failed: string[]
}

/** The job now (or the last one), asked again every few seconds while it runs; every screen is told to read again as it moves. */
export const useJob = (): { job: Job | null; start: (label: string, steps: JobStep[]) => Promise<string>; stop: () => Promise<void> } => {
  const [job, setJob] = useState<Job | null>(null)
  const running = job?.state === 'running'
  useEffect(() => {
    let live = true
    const ask = async (): Promise<void> => {
      const r = await op<{ job: Job | null }>('knowledge.jobStatus')
      if (!live || r.isError) return
      setJob((was) => {
        if (was && (was.done !== r.data?.job?.done || was.state !== r.data?.job?.state || was.phase !== r.data?.job?.phase)) refreshKnowledge()
        return r.data?.job ?? null
      })
    }
    void ask()
    if (!running) return () => { live = false }
    const timer = setInterval(() => void ask(), 4000)
    return () => {
      live = false
      clearInterval(timer)
    }
  }, [running])
  return {
    job,
    start: async (label, steps) => {
      const r = await op<{ job: Job }>('knowledge.jobStart', { label, steps })
      if (!r.isError && r.data) setJob(r.data.job)
      return r.isError ? r.statusMessage : ''
    },
    stop: async () => {
      await op('knowledge.jobStop')
    }
  }
}

/** One line of progress for the job: what it is, how many are done, which one it is on, what failed. Nothing when there has been no job. */
export const JobBar = ({ job, stop }: { job: Job | null; stop: () => Promise<void> }) => {
  const t = useT()
  if (!job) return null
  return (
    <Stack spacing={0.5} sx={{ p: 1, border: 1, borderColor: 'divider', borderRadius: 1 }}>
      <Typography variant="subtitle2">{`${job.label}: ${t(`know.job.${job.state}`)} ${job.done} / ${job.total}`}</Typography>
      {job.state === 'running' && <LinearProgress variant="determinate" value={(100 * job.done) / Math.max(job.total, 1)} />}
      {job.current && <Typography variant="caption">{`${t('know.layer.running')}: ${job.current}${job.phase ? ` · ${job.phase.replace('-', ' ')}` : ''}`}</Typography>}
      {job.state === 'running' && (
        <Typography variant="caption" color="text.secondary">
          {t('know.job.leave')}
        </Typography>
      )}
      {job.state === 'running' && (
        <Button size="small" sx={{ alignSelf: 'flex-start' }} onClick={() => void stop()}>
          {t('know.job.stop')}
        </Button>
      )}
      {job.failed.length > 0 && <Alert severity="warning">{job.failed.join('; ')}</Alert>}
    </Stack>
  )
}
