import { useEffect } from 'react'
import { Box, Typography } from '@mui/material'
import { bavansLogoSvg } from './bavansLogo'

export interface SplashLetter {
  letter: string
  caption?: string
}

export interface SplashProps {
  brand: string
  tagline: string
  letters?: SplashLetter[]
  onDone: () => void
}

const reducedMotion = (): boolean =>
  typeof window !== 'undefined' &&
  typeof window.matchMedia === 'function' &&
  window.matchMedia('(prefers-reduced-motion: reduce)').matches

/** Time the BAVANS reveal (520ms + 400ms stagger), or a short pause when motion is reduced. */
const revealDuration = (): number => (reducedMotion() ? 180 : 1080)

const revealStyles = `
.chakra-splash-bavans svg { display: block; width: 100%; height: auto; }
.chakra-splash-bavans #letter-v { animation: chakra-bavans-in 520ms cubic-bezier(0.22, 1, 0.36, 1) 80ms both; }
.chakra-splash-bavans #letter-b { animation: chakra-bavans-in 520ms cubic-bezier(0.22, 1, 0.36, 1) 240ms both; }
.chakra-splash-bavans #letter-a1,
.chakra-splash-bavans #letter-a2,
.chakra-splash-bavans #letter-n,
.chakra-splash-bavans #letter-s { animation: chakra-bavans-in 520ms cubic-bezier(0.22, 1, 0.36, 1) 400ms both; }
@keyframes chakra-bavans-in {
  from { opacity: 0; transform: translateY(6px); }
  to { opacity: 1; transform: translateY(0); }
}
@media (prefers-reduced-motion: reduce) {
  .chakra-splash-bavans g { animation: none !important; }
}
`

/** Shows the BAVANS wordmark with Drishti's staggered reveal, then calls onDone. */
export const Splash = ({ tagline, onDone }: SplashProps) => {
  useEffect(() => {
    const t = setTimeout(onDone, revealDuration())
    return () => clearTimeout(t)
  }, [onDone])

  return (
    <Box
      sx={{ minHeight: '100vh', display: 'grid', placeItems: 'center', textAlign: 'center' }}
      data-testid="splash"
    >
      <style>{revealStyles}</style>
      <Box>
        <Box
          className="chakra-splash-bavans"
          sx={{ width: 'min(360px, 72vw)', mx: 'auto', color: 'primary.main' }}
          dangerouslySetInnerHTML={{ __html: bavansLogoSvg }}
        />
        <Typography sx={{ mt: 3 }} color="text.secondary">
          {tagline}
        </Typography>
      </Box>
    </Box>
  )
}
