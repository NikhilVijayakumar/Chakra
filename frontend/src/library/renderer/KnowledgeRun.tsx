// Which harness and which model do the work: for making and updating data and knowledge, and for judging a store with a model.
import { Alert, Autocomplete, Box, Button, Chip, Stack, TextField, Typography } from '@mui/material'
import { useState } from 'react'
import { op, useLoad, useT, useToast } from './knowledgeKit'

interface Harnesses {
  harnesses: { harness: string; label?: string; models: string[]; default: string }[]
}
export interface Pick {
  harness: string
  model: string
}

/** A harness (shown by the label the backend gives it: Manas, Claude, Codex, Antigravity, OpenCode) and one of the models it offers. Empty means the owner's own setting for that harness. */
export const HarnessPick = ({
  label,
  value,
  onChange
}: {
  label: string
  value: Pick
  onChange: (p: Pick) => void
}) => {
  const t = useT()
  const { data } = useLoad<Harnesses>('studio.harnessModels')
  const all = data?.harnesses ?? []
  const models = all.find((h) => h.harness === value.harness)?.models ?? []
  return (
    <Stack direction="row" spacing={1} alignItems="center">
      <Typography variant="caption" sx={{ width: 90 }}>
        {label}
      </Typography>
      <Autocomplete
        size="small"
        sx={{ width: 160 }}
        options={all.map((h) => h.harness)}
        getOptionLabel={(id) => all.find((h) => h.harness === id)?.label ?? id}
        value={value.harness || null}
        onChange={(_, v) => onChange({ harness: v ?? '', model: '' })}
        renderInput={(p) => <TextField {...p} label={t('know.run.harness')} />}
      />
      <Autocomplete
        freeSolo
        size="small"
        sx={{ width: 260 }}
        options={models}
        value={value.model}
        onInputChange={(_, v) => onChange({ harness: value.harness, model: v })}
        renderInput={(p) => <TextField {...p} label={t('know.run.model')} />}
      />
    </Stack>
  )
}

interface Config {
  admin?: string
  harness?: string
  model?: string
  reviewHarness?: string
  reviewModel?: string
}

/** Who makes the company's knowledge and who reviews it. Kept with the company's setup, so every later run and update uses it. */
export const WhoRuns = ({
  app,
  config,
  roles,
  onDone
}: {
  app: string
  config: Config
  roles: string[]
  onDone: () => unknown
}) => {
  const t = useT()
  const toast = useToast()
  const [admin, setAdmin] = useState(config.admin ?? '')
  const [work, setWork] = useState<Pick>({
    harness: config.harness ?? '',
    model: config.model ?? ''
  })
  const [review, setReview] = useState<Pick>({
    harness: config.reviewHarness ?? '',
    model: config.reviewModel ?? ''
  })
  const save = async (): Promise<void> => {
    const r = await op('knowledge.flowChoose', {
      app,
      admin,
      harness: work.harness,
      model: work.model,
      reviewHarness: review.harness,
      reviewModel: review.model
    })
    if (r.isError) return toast.show(r.statusMessage || t('common.failed'), 'error')
    toast.show(t('know.run.saved'))
    await onDone()
  }
  return (
    <Stack spacing={1} sx={{ pt: 1 }}>
      {toast.node}
      <Typography variant="caption" color="text.secondary">
        {t('know.run.note')}
      </Typography>
      <HarnessPick label={t('know.run.work')} value={work} onChange={setWork} />
      <HarnessPick label={t('know.run.review')} value={review} onChange={setReview} />
      <Autocomplete
        size="small"
        sx={{ width: 300 }}
        options={roles}
        value={admin || null}
        onChange={(_, v) => setAdmin(v ?? '')}
        renderInput={(p) => <TextField {...p} label={t('know.audit.adminRole')} />}
      />
      <Button
        size="small"
        variant="outlined"
        sx={{ alignSelf: 'flex-start' }}
        onClick={() => void save()}
      >
        {t('know.save')}
      </Button>
    </Stack>
  )
}

export interface Analysis {
  at: string
  harness: string
  model: string
  cut: boolean
  summary: string
  needs: { need: string; state: string; evidence: string; add: string }[]
  contradictions: string[]
  unrelated: string[]
}
const STATE: Record<string, 'success' | 'warning' | 'error'> = {
  covered: 'success',
  partial: 'warning',
  missing: 'error'
}

/** What a model made of a store's data against what it needs: a judgement that can differ from run to run, shown with who gave it and when. */
export const AnalysisView = ({ a }: { a: Analysis }) => {
  const t = useT()
  return (
    <Stack spacing={0.5}>
      <Typography
        variant="caption"
        color="text.secondary"
      >{`${t('know.ai.by')} ${a.harness} / ${a.model} · ${a.at}${a.cut ? ` · ${t('know.ai.cut')}` : ''}`}</Typography>
      {a.summary && <Typography variant="body2">{a.summary}</Typography>}
      {a.needs.map((n, i) => (
        <Box key={i}>
          <Stack direction="row" spacing={1} alignItems="center">
            <Chip
              size="small"
              color={STATE[n.state] ?? 'default'}
              label={t(`know.ai.${n.state}`)}
            />
            <Typography variant="body2">{n.need}</Typography>
          </Stack>
          {n.evidence && (
            <Typography
              variant="caption"
              color="text.secondary"
              display="block"
            >{`${t('know.ai.evidence')}: ${n.evidence}`}</Typography>
          )}
          {n.add && (
            <Typography
              variant="caption"
              display="block"
            >{`${t('know.ai.add')}: ${n.add}`}</Typography>
          )}
        </Box>
      ))}
      {a.contradictions.length > 0 && (
        <Typography variant="overline">{t('know.ai.contradictions')}</Typography>
      )}
      {a.contradictions.map((c, i) => (
        <Typography key={i} variant="body2">{`• ${c}`}</Typography>
      ))}
      {a.unrelated.length > 0 && (
        <Typography
          variant="caption"
          color="text.secondary"
        >{`${t('know.ai.unrelated')}: ${a.unrelated.join(' · ')}`}</Typography>
      )}
    </Stack>
  )
}

/** Ask a model to judge one store. A model runs, so it waits for a person to press it. */
export const AskModel = ({
  store,
  current,
  onDone
}: {
  store: string
  current?: Analysis | null
  onDone: () => unknown
}) => {
  const t = useT()
  const toast = useToast()
  const [pick, setPick] = useState<Pick>({ harness: '', model: '' })
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const go = async (): Promise<void> => {
    setBusy(true)
    const r = await op('knowledge.analyse', { store, ...pick })
    setBusy(false)
    if (r.isError) return toast.show(r.statusMessage || t('common.failed'), 'error')
    await onDone()
  }
  return (
    <Stack spacing={0.5}>
      {toast.node}
      <Stack direction="row" spacing={1}>
        <Button size="small" onClick={() => setOpen(!open)}>
          {current ? t('know.ai.again') : t('know.ai.ask')}
        </Button>
      </Stack>
      {open && (
        <Stack spacing={1}>
          <Alert severity="info">{t('know.ai.note')}</Alert>
          <HarnessPick label={t('know.run.work')} value={pick} onChange={setPick} />
          <Button
            size="small"
            variant="contained"
            disabled={busy}
            sx={{ alignSelf: 'flex-start' }}
            onClick={() => void go()}
          >
            {busy ? t('know.ai.running') : t('know.ai.run')}
          </Button>
        </Stack>
      )}
      {current && <AnalysisView a={current} />}
    </Stack>
  )
}

// ---- the knowledge admin's checks

export interface Audit {
  store: string
  role: string
  for: string[]
  admin: string
  adminRole: string
  harness: string
  model: string
  at: string
  cut: boolean
  summary: string
  fixes: string[]
  checks: { check: string; state: string; note: string }[]
}
const OK: Record<string, 'success' | 'warning' | 'error'> = {
  ok: 'success',
  weak: 'warning',
  bad: 'error'
}

export const AuditView = ({ a }: { a: Audit }) => {
  const t = useT()
  return (
    <Stack spacing={0.5}>
      <Typography variant="caption" color="text.secondary">
        {`${t('know.audit.by')} ${a.admin} (${a.adminRole}) · ${a.harness} / ${a.model} · ${a.at} · ${t('know.audit.for')}: ${a.for.join(', ') || '—'}${a.cut ? ` · ${t('know.ai.cut')}` : ''}`}
      </Typography>
      {a.summary && <Typography variant="body2">{a.summary}</Typography>}
      {a.checks.map((c) => (
        <Stack key={c.check} direction="row" spacing={1} alignItems="flex-start">
          <Chip
            size="small"
            sx={{ minWidth: 96 }}
            color={OK[c.state] ?? 'default'}
            label={t(`know.audit.${c.check}`)}
          />
          <Typography variant="caption">{c.note}</Typography>
        </Stack>
      ))}
      {a.fixes.map((f, i) => (
        <Typography key={i} variant="body2">{`→ ${f}`}</Typography>
      ))}
    </Stack>
  )
}

export interface JudgedStore {
  id: string
  title: string
  owners: string[]
  memberRoles: string[]
  ai?: Analysis | null
  audit?: Audit | null
  roleAudits: Record<string, Audit>
}

/** The checks a model makes, by the company's knowledge admin: of each store and of each store as a role has it. Opinions, not measurements; they can differ from run to run and change no status. */
export const JudgedView = ({
  admin,
  stores,
  onDone
}: {
  admin: { role: string; holder: string; roles: string[] }
  stores: JudgedStore[]
  onDone: () => unknown
}) => {
  const t = useT()
  const toast = useToast()
  const [pick, setPick] = useState<Pick>({ harness: '', model: '' })
  const [busy, setBusy] = useState('')
  const run = async (store: string, role = ''): Promise<boolean> => {
    setBusy(`${store}|${role}`)
    const r = await op('knowledge.audit', { store, role, ...pick })
    setBusy('')
    if (r.isError) toast.show(r.statusMessage || t('common.failed'), 'error')
    await onDone()
    return !r.isError
  }
  const all = async (): Promise<void> => {
    for (const s of stores) {
      if (!(await run(s.id))) return
      for (const role of s.memberRoles.includes('all') ? admin.roles : s.memberRoles)
        if (!(await run(s.id, role))) return
    }
  }
  if (!admin.role) return <Alert severity="info">{t('know.audit.noAdmin')}</Alert>
  return (
    <Stack spacing={1.5} sx={{ py: 1 }}>
      {toast.node}
      <Alert severity="info">{t('know.audit.note')}</Alert>
      <Alert severity={admin.holder ? 'success' : 'error'}>
        {admin.holder
          ? `${t('know.audit.admin')}: ${admin.holder} (${admin.role})`
          : `${t('know.health.gaps')}: ${admin.role}`}
      </Alert>
      <HarnessPick label={t('know.run.work')} value={pick} onChange={setPick} />
      <Button
        variant="contained"
        disabled={!!busy || !admin.holder}
        sx={{ alignSelf: 'flex-start' }}
        onClick={() => void all()}
      >
        {busy ? t('know.ai.running') : t('know.audit.all')}
      </Button>
      {stores.map((s) => {
        const roles = s.memberRoles.includes('all') ? admin.roles : s.memberRoles
        return (
          <Stack
            key={s.id}
            spacing={0.75}
            sx={{ p: 1, border: 1, borderColor: 'divider', borderRadius: 1 }}
          >
            <Stack direction="row" spacing={1} alignItems="center">
              <Typography variant="subtitle1" sx={{ flex: 1 }}>
                {s.title}
              </Typography>
              <Button
                size="small"
                disabled={!!busy || !admin.holder}
                onClick={() => void run(s.id)}
              >
                {busy === `${s.id}|`
                  ? t('know.ai.running')
                  : s.audit
                    ? t('know.audit.again')
                    : t('know.audit.store')}
              </Button>
            </Stack>
            {s.audit && <AuditView a={s.audit} />}
            <Typography variant="overline">{t('know.audit.roles')}</Typography>
            {roles.map((r) => (
              <Stack key={r} spacing={0.5}>
                <Stack direction="row" spacing={1} alignItems="center">
                  <Typography variant="body2" sx={{ flex: 1 }}>
                    {r}
                  </Typography>
                  <Button
                    size="small"
                    disabled={!!busy || !admin.holder}
                    onClick={() => void run(s.id, r)}
                  >
                    {busy === `${s.id}|${r}`
                      ? t('know.ai.running')
                      : s.roleAudits[r]
                        ? t('know.audit.again')
                        : t('know.audit.role')}
                  </Button>
                </Stack>
                {s.roleAudits[r] && <AuditView a={s.roleAudits[r]} />}
              </Stack>
            ))}
            <AskModel store={s.id} current={s.ai} onDone={onDone} />
          </Stack>
        )
      })}
    </Stack>
  )
}
