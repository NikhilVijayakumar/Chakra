// A store's own templates for its data and its knowledge. There is no universal template: the store's owner defines one per kind of document, and Samanvaya keeps it.
import {
  Button,
  Checkbox,
  Chip,
  FormControlLabel,
  IconButton,
  Stack,
  TextField,
  Typography
} from '@mui/material'
import { useState } from 'react'
import { op, useLoad, useT, useToast } from './knowledgeKit'

export interface DocTemplate {
  id: string
  store: string
  kind: string
  name: string
  guidance: string
  sections: { heading: string; guidance: string; required: boolean }[]
  skeleton: string
}
interface Listing {
  templates: DocTemplate[]
  kinds: string[]
}

/** The templates in force for one store. */
export const useTemplates = (store: string) => useLoad<Listing>('knowledge.templateList', { store })

/** Define, change or remove the store's template for each kind of document. */
export const Templates = ({ store }: { store: string }) => {
  const t = useT()
  const toast = useToast()
  const { data, reload } = useTemplates(store)
  const [kind, setKind] = useState('')
  const [name, setName] = useState('')
  const [guidance, setGuidance] = useState('')
  const [sections, setSections] = useState<DocTemplate['sections']>([])
  const open = (k: string): void => {
    const own = data?.templates.find((x) => x.kind === k)
    setKind(k)
    setName(own?.name ?? '')
    setGuidance(own?.guidance ?? '')
    setSections(own?.sections ?? [{ heading: '', guidance: '', required: true }])
  }
  const change = (i: number, patch: Partial<DocTemplate['sections'][number]>): void =>
    setSections(sections.map((x, n) => (n === i ? { ...x, ...patch } : x)))
  const done = async (r: { isError: boolean; statusMessage: string }): Promise<void> => {
    if (r.isError) return toast.show(r.statusMessage || t('common.failed'), 'error')
    setKind('')
    await reload()
  }
  return (
    <Stack spacing={1}>
      {toast.node}
      <Typography variant="overline">{t('know.tpl.title')}</Typography>
      <Typography variant="caption" color="text.secondary">
        {t('know.tpl.note')}
      </Typography>
      <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
        {(data?.kinds ?? []).map((k) => {
          const own = data?.templates.find((x) => x.kind === k)
          return (
            <Chip
              key={k}
              color={own ? 'primary' : 'default'}
              variant={kind === k ? 'filled' : 'outlined'}
              onClick={() => open(k)}
              label={`${t(`know.tpl.kind.${k}`)}${own ? ` · ${own.sections.length}` : ''}`}
            />
          )
        })}
      </Stack>
      {kind && (
        <Stack spacing={1} sx={{ p: 1, border: 1, borderColor: 'divider', borderRadius: 1 }}>
          <Typography variant="subtitle2">{t(`know.tpl.kind.${kind}`)}</Typography>
          <TextField
            size="small"
            label={t('know.tpl.name')}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <TextField
            size="small"
            multiline
            minRows={2}
            label={t('know.tpl.guidance')}
            value={guidance}
            onChange={(e) => setGuidance(e.target.value)}
          />
          {sections.map((x, i) => (
            <Stack key={i} direction="row" spacing={1} alignItems="flex-start">
              <TextField
                size="small"
                label={t('know.tpl.heading')}
                value={x.heading}
                onChange={(e) => change(i, { heading: e.target.value })}
                sx={{ width: 200 }}
              />
              <TextField
                size="small"
                fullWidth
                label={t('know.tpl.says')}
                value={x.guidance}
                onChange={(e) => change(i, { guidance: e.target.value })}
              />
              <FormControlLabel
                control={
                  <Checkbox
                    checked={x.required}
                    onChange={(e) => change(i, { required: e.target.checked })}
                  />
                }
                label={t('know.tpl.required')}
              />
              <IconButton
                aria-label={t('know.tpl.remove')}
                onClick={() => setSections(sections.filter((_, n) => n !== i))}
              >
                {'×'}
              </IconButton>
              <IconButton
                aria-label={t('know.tpl.up')}
                disabled={i === 0}
                onClick={() =>
                  setSections(
                    sections.map((s, n) =>
                      n === i - 1 ? sections[i] : n === i ? sections[i - 1] : s
                    )
                  )
                }
              >
                {'↑'}
              </IconButton>
            </Stack>
          ))}
          <Stack direction="row" spacing={1}>
            <Button
              size="small"
              onClick={() =>
                setSections([...sections, { heading: '', guidance: '', required: true }])
              }
            >
              {t('know.tpl.addSection')}
            </Button>
            <Button
              size="small"
              variant="contained"
              disabled={!sections.some((x) => x.heading.trim())}
              onClick={() =>
                void op('knowledge.templateSave', { store, kind, name, guidance, sections }).then(
                  done
                )
              }
            >
              {t('know.save')}
            </Button>
            {data?.templates.some((x) => x.kind === kind) && (
              <Button
                size="small"
                color="warning"
                onClick={() => void op('knowledge.templateRetire', { store, kind }).then(done)}
              >
                {t('know.tpl.retire')}
              </Button>
            )}
            <Button size="small" onClick={() => setKind('')}>
              {t('common.cancel')}
            </Button>
          </Stack>
        </Stack>
      )}
    </Stack>
  )
}
