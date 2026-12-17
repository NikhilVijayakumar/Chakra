// The suite's knowledge map, the same in every Chakra app: browse the layers, add notes and branches, connect folders,
// and fill what is missing. Pick a node to read it, double-click to go a level down.
import {
  Alert,
  Autocomplete,
  Box,
  Breadcrumbs,
  Button,
  createFilterOptions,
  Dialog,
  DialogContent,
  DialogTitle,
  IconButton,
  Link,
  List,
  ListItemButton,
  ListItemText,
  Stack,
  TextField,
  Tooltip,
  Typography
} from '@mui/material'
import { GraphExplorer, MarkdownBody, type GraphNode } from '@nikhilvijayakumar/prati'
import { useCallback, useEffect, useState } from 'react'
import type { Op } from '../shared/contract'
import { call } from './api'
import type { Strings } from './strings'

interface Node {
  id: string
  title: string
  kind: string
  body: string
  topics: string[]
  crumbs: { id: string; title: string }[]
  confirmable: boolean
  children: { id: string; label: string; kind: string; state: string }[]
  links: { from: string; to: string; rel: string }[]
}
interface Person {
  id: string
  name: string
  role: string
  app: string
}
interface Gap {
  node: string
  key: string
  title: string
  why: string
  at: string
  messages: { who: string; text: string; at: string }[]
}

const FIRST = createFilterOptions<Person>({ limit: 50 }) // thousands of employees: type to narrow

/** One read of an op, again whenever `payload` changes or `reload` is called. */
const useOp = <T,>(name: Op, payload: Record<string, unknown>) => {
  const key = JSON.stringify(payload)
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const reload = useCallback(async () => {
    const r = await call<T>(name, JSON.parse(key))
    setError(r.ok ? '' : r.error.message)
    setData(r.ok ? r.data : null)
  }, [name, key])
  useEffect(() => {
    void reload()
  }, [reload])
  return { data, error, reload }
}

/** Run an op for a button: its error is shown, its result passed on. */
const useSend = () => {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const send = async <T,>(
    name: Op,
    payload: Record<string, unknown>,
    then?: (data: T) => unknown
  ) => {
    setBusy(true)
    const r = await call<T>(name, payload)
    setBusy(false)
    setError(r.ok ? '' : r.error.message)
    if (r.ok) await then?.(r.data)
  }
  return { busy, send, alert: error ? <Alert severity="error">{error}</Alert> : null }
}

const Reader = ({
  id,
  as,
  strings,
  onOpen
}: {
  id: string
  as: string
  strings: Strings
  onOpen: (id: string) => void
}) => {
  const { data, error, reload } = useOp<Node>('knowledge.open', { id, as })
  const action = useSend()
  if (!data) return error ? <Alert severity="error">{error}</Alert> : null
  return (
    <Stack spacing={1}>
      <Typography variant="subtitle1">{data.title}</Typography>
      {data.topics.length > 0 && (
        <Typography variant="caption" color="text.secondary">
          {data.topics.join(' · ')}
        </Typography>
      )}
      <Button
        size="small"
        variant="outlined"
        sx={{ alignSelf: 'flex-start' }}
        onClick={() => onOpen(id)}
      >
        {strings.mapOpen}
      </Button>
      {action.alert}
      {data.confirmable && (
        <Alert
          severity="warning"
          action={
            <Button size="small" disabled={action.busy} onClick={() => void action.send('knowledge.confirm', { id }, reload)}>
              {strings.mapConfirm}
            </Button>
          }
        >
          {strings.mapDraftNote}
        </Alert>
      )}
      {data.body && <MarkdownBody content={data.body} linkMode="text" />}
    </Stack>
  )
}

const Writer = ({
  node,
  strings,
  onDone
}: {
  node: string
  strings: Strings
  onDone: () => unknown
}) => {
  const empty = { title: '', body: '', topics: '', name: '', folder: '' }
  const [form, setForm] = useState(empty)
  const { busy, send, alert } = useSend()
  const set = (key: keyof typeof empty) => (e: { target: { value: string } }) =>
    setForm({ ...form, [key]: e.target.value })
  const done = async () => {
    setForm(empty)
    await onDone()
  }
  return (
    <Stack spacing={1}>
      {alert}
      <Typography variant="overline">{strings.mapAddNote}</Typography>
      <TextField size="small" label={strings.mapTitle} value={form.title} onChange={set('title')} />
      <TextField
        size="small"
        label={strings.mapText}
        multiline
        minRows={3}
        value={form.body}
        onChange={set('body')}
      />
      <TextField
        size="small"
        label={strings.mapTopics}
        value={form.topics}
        onChange={set('topics')}
      />
      <Button
        variant="contained"
        sx={{ alignSelf: 'flex-start' }}
        disabled={busy || !form.title.trim() || !form.body.trim()}
        onClick={() =>
          void send(
            'knowledge.noteSave',
            { node, title: form.title, body: form.body, topics: form.topics, confirm: true },
            done
          )
        }
      >
        {strings.mapSave}
      </Button>
      <Typography variant="overline">{strings.mapAddStore}</Typography>
      <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
        <TextField
          size="small"
          label={strings.mapStoreName}
          value={form.name}
          onChange={set('name')}
        />
        <TextField
          size="small"
          sx={{ flex: 1, minWidth: 260 }}
          label={strings.mapFolder}
          value={form.folder}
          onChange={set('folder')}
        />
        <Button
          disabled={busy || !form.name.trim() || !form.folder.trim()}
          onClick={() =>
            void send(
              'knowledge.storeDeclare',
              { node, name: form.name, folder: form.folder },
              done
            )
          }
        >
          {strings.mapConnect}
        </Button>
      </Stack>
    </Stack>
  )
}

const Fill = ({ gap, strings, onDone }: { gap: Gap; strings: Strings; onDone: () => unknown }) => {
  const [say, setSay] = useState('')
  const [text, setText] = useState('')
  const [at, setAt] = useState(gap.at.replace(' ', 'T'))
  const { busy, send, alert } = useSend()
  const of = { node: gap.node, key: gap.key }
  return (
    <Stack spacing={1}>
      {alert}
      <Typography variant="subtitle1">{gap.title}</Typography>
      <Typography variant="body2" color="text.secondary">
        {gap.why}
      </Typography>
      {gap.messages.map((m, i) => (
        <Box key={i} sx={{ pl: m.who === 'person' ? 4 : 0 }}>
          <Typography
            variant="caption"
            color="text.secondary"
          >{`${m.who === 'person' ? strings.mapYou : strings.mapCeo} · ${m.at}`}</Typography>
          <MarkdownBody content={m.text} linkMode="text" />
        </Box>
      ))}
      <TextField
        size="small"
        multiline
        label={strings.mapSay}
        value={say}
        onChange={(e) => setSay(e.target.value)}
      />
      <Stack direction="row" spacing={1}>
        <Button
          variant="outlined"
          disabled={busy}
          onClick={() =>
            void send('knowledge.gapDiscuss', { ...of, text: say }, async () => {
              setSay('')
              await onDone()
            })
          }
        >
          {say.trim() ? strings.mapSend : strings.mapDiscuss}
        </Button>
        <Button
          variant="outlined"
          disabled={busy}
          onClick={() =>
            void send<{ text: string }>('knowledge.gapDraft', of, (d) => setText(d.text))
          }
        >
          {strings.mapDraft}
        </Button>
      </Stack>
      <TextField
        size="small"
        multiline
        minRows={4}
        label={strings.mapDocument}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <Button
        variant="contained"
        sx={{ alignSelf: 'flex-start' }}
        disabled={busy || !text.trim()}
        onClick={() => void send('knowledge.gapSave', { ...of, text }, onDone)}
      >
        {strings.mapSave}
      </Button>
      <Stack direction="row" spacing={1} alignItems="center">
        <TextField
          size="small"
          type="datetime-local"
          label={strings.mapWhen}
          value={at}
          onChange={(e) => setAt(e.target.value)}
          InputLabelProps={{ shrink: true }}
        />
        <Button
          disabled={busy || !at}
          onClick={() => void send('knowledge.gapBook', { ...of, at }, onDone)}
        >
          {strings.mapBook}
        </Button>
      </Stack>
    </Stack>
  )
}

const Missing = ({
  id,
  strings,
  onChanged
}: {
  id: string
  strings: Strings
  onChanged: () => unknown
}) => {
  const { data, error, reload } = useOp<{ gaps: Gap[]; total: number }>('knowledge.gaps', { id })
  const [picked, setPicked] = useState('')
  if (error) return <Alert severity="error">{error}</Alert>
  if (!data) return null
  const gap = data.gaps.find((g) => `${g.node}#${g.key}` === picked)
  return (
    <Box>
      <Typography variant="h6">{`${strings.mapMissing}: ${data.total}`}</Typography>
      <Typography variant="caption" color="text.secondary">
        {strings.mapMissingNote}
      </Typography>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={2} alignItems="flex-start">
        <List dense sx={{ width: { xs: '100%', md: 380 }, maxHeight: 420, overflow: 'auto' }}>
          {data.gaps.map((g) => (
            <ListItemButton
              key={`${g.node}#${g.key}`}
              selected={picked === `${g.node}#${g.key}`}
              onClick={() => setPicked(`${g.node}#${g.key}`)}
            >
              <ListItemText
                primary={g.title}
                secondary={`${g.node.split('/').slice(1).join(' › ')}${g.at ? ` · ${g.at}` : ''}`}
              />
            </ListItemButton>
          ))}
        </List>
        <Box sx={{ flex: 1, minWidth: 0, width: '100%' }}>
          {gap && (
            <Fill
              key={picked}
              gap={gap}
              strings={strings}
              onDone={async () => {
                await reload()
                await onChanged()
              }}
            />
          )}
        </Box>
      </Stack>
    </Box>
  )
}

const KnowledgeMap = ({ strings }: { strings: Strings }) => {
  const [id, setId] = useState('company')
  const [picked, setPicked] = useState('')
  const [as, setAs] = useState('')
  const { data, error, reload } = useOp<Node>('knowledge.open', { id, as })
  const who = useOp<{ people: Person[]; knows: string; starts: string[] }>('knowledge.people', {
    id: as
  })
  const go = useCallback((next: string) => {
    setId(next)
    setPicked('')
  }, [])
  const select = useCallback((n: GraphNode) => setPicked(n.id), [])
  const drill = useCallback((n: GraphNode) => go(n.id), [go])
  const people = who.data?.people ?? []
  const nodes: GraphNode[] = data
    ? [{ id: data.id, kind: data.kind, label: data.title }, ...data.children]
    : []
  const edges = data
    ? [...data.children.map((c) => ({ from: data.id, to: c.id, rel: 'holds' })), ...data.links]
    : []
  return (
    <Stack spacing={2}>
      <Autocomplete
        size="small"
        sx={{ pt: 1 }}
        options={people}
        filterOptions={FIRST}
        getOptionLabel={(p) => `${p.name} · ${p.role} · ${p.app}`}
        isOptionEqualToValue={(a, b) => a.id === b.id}
        value={people.find((p) => p.id === as) ?? null}
        onChange={(_, v) => {
          setAs(v?.id ?? '')
          go('company')
        }}
        renderInput={(p) => <TextField {...p} label={strings.mapViewAs} />}
      />
      {as && who.data && (
        <Stack direction={{ xs: 'column', md: 'row' }} spacing={2}>
          <List dense sx={{ minWidth: 240 }}>
            {who.data.starts.map((s) => (
              <ListItemButton key={s} onClick={() => go(s)}>
                <ListItemText primary={s.split('/').slice(1).join(' › ')} />
              </ListItemButton>
            ))}
          </List>
          <Box sx={{ flex: 1, maxHeight: 260, overflow: 'auto' }}>
            <MarkdownBody content={who.data.knows} linkMode="text" />
          </Box>
        </Stack>
      )}
      {error && <Alert severity="error">{error}</Alert>}
      {data && (
        <>
          <Breadcrumbs>
            {data.crumbs.map((c) => (
              <Link key={c.id} component="button" underline="hover" onClick={() => go(c.id)}>
                {c.title}
              </Link>
            ))}
          </Breadcrumbs>
          <Stack direction={{ xs: 'column', lg: 'row' }} spacing={2} alignItems="flex-start">
            <Box sx={{ flex: 1, minWidth: 0, width: '100%' }}>
              <GraphExplorer
                nodes={nodes}
                edges={edges}
                layout="force"
                selectedId={picked || data.id}
                onSelect={select}
                onDrill={drill}
                height={520}
              />
            </Box>
            <Box sx={{ width: { xs: '100%', lg: 420 }, maxHeight: 520, overflow: 'auto' }}>
              <Reader
                key={`${picked || data.id}|${as}`}
                id={picked || data.id}
                as={as}
                strings={strings}
                onOpen={go}
              />
            </Box>
          </Stack>
          {!as && <Missing key={data.id} id={data.id} strings={strings} onChanged={reload} />}
          {!as && <Writer node={picked || data.id} strings={strings} onDone={reload} />}
        </>
      )}
    </Stack>
  )
}

export const KnowledgeButton = ({
  strings,
  onOpen
}: {
  strings: Strings
  /** App tabs are native views above this page: show the home tab first, or the dialog is hidden under them. */ onOpen: () => void
}) => {
  const [open, setOpen] = useState(false)
  return (
    <>
      <Tooltip title={strings.mapName}>
        <IconButton
          aria-label={strings.mapName}
          onClick={() => {
            onOpen()
            setOpen(true)
          }}
        >
          {'🧠'}
        </IconButton>
      </Tooltip>
      <Dialog fullScreen open={open} onClose={() => setOpen(false)}>
        <DialogTitle sx={{ display: 'flex', justifyContent: 'space-between' }}>
          {strings.mapName}
          <Button onClick={() => setOpen(false)}>{strings.mapClose}</Button>
        </DialogTitle>
        <DialogContent>{open && <KnowledgeMap strings={strings} />}</DialogContent>
      </Dialog>
    </>
  )
}
