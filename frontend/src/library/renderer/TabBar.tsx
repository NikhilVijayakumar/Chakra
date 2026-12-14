import CloseIcon from '@mui/icons-material/Close'
import HomeIcon from '@mui/icons-material/Home'
import { Box, Button, IconButton, Tab, Tabs } from '@mui/material'
import type { ReactNode } from 'react'
import { TAB_BAR_HEIGHT } from '../shared/contract'
import type { TabsState } from '../shared/contract'
import { useStrings } from './prefs'
import type { Strings } from './strings'

/**
 * Browser-style tabs: the launcher first (it has no close button), then each open app with its own. Closing an app
 * destroys it, which frees its memory, and shows the tab to its left.
 */
export const TabBar = ({ tabs, active, onActivate, onClose, onHome, trailing, standalone, strings: stringsProp }: TabsState & {
  /** One app: no app list tab and nothing to close. */
  standalone?: boolean
  /** Shown at the right end of the strip (preferences). */
  trailing?: ReactNode
  onActivate: (id: string | null) => void
  onClose: (id: string) => void
  /** A suite tab showing one of its apps: back to the suite's own home page, in the same tab. */
  onHome?: (id: string) => void
  strings?: Strings
}) => {
  const strings = useStrings(stringsProp)
  return (
  <Box sx={{ height: TAB_BAR_HEIGHT, borderBottom: 1, borderColor: 'divider', bgcolor: 'background.paper', display: 'flex', alignItems: 'center' }}>
    <Tabs value={active ?? (standalone ? false : '__launcher')} onChange={(_e, v: string) => onActivate(v === '__launcher' ? null : v)}
      variant="scrollable" scrollButtons="auto" aria-label={strings.tabs} sx={{ minHeight: TAB_BAR_HEIGHT, flex: 1, minWidth: 0 }}>
      {!standalone && <Tab value="__launcher" label={strings.launcherTab} sx={{ minHeight: TAB_BAR_HEIGHT }} />}
      {tabs.map((t) => (
        <Tab key={t.id} value={t.id} sx={{ minHeight: TAB_BAR_HEIGHT, textTransform: 'none' }}
          label={
            <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5 }}>
              {t.name}
              {!standalone && <IconButton component="span" size="small" role="button" aria-label={strings.closeTab.replace('{name}', t.name)}
                onClick={(e) => { e.stopPropagation(); onClose(t.id) }}>
                <CloseIcon fontSize="inherit" />
              </IconButton>}
            </Box>
          } />
      ))}
    </Tabs>
    {onHome && tabs.find((t) => t.id === active)?.inside && (
      <Button size="small" startIcon={<HomeIcon />} onClick={() => onHome(active!)} sx={{ textTransform: 'none', flexShrink: 0 }}>
        {strings.suiteHome.replace('{name}', tabs.find((t) => t.id === active)!.name)}
      </Button>
    )}
    {trailing}
  </Box>
  )
}
