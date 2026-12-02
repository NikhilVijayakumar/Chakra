# Interface and Data Contract: splash-bavans-logo-animation

## Operations

No IPC operation, CLI command or network request is added or changed.

The affected internal contract is the renderer component:

```ts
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

export const Splash: (props: SplashProps) => ReactElement
```

- **Inputs:** `tagline` and `onDone` remain required; `brand` and `letters` remain accepted for compatibility.
- **Outputs:** a full-viewport splash containing the BAVANS wordmark and the tagline.
- **Postcondition:** `onDone` is invoked once after the reveal, or after a short delay when reduced motion is requested.
- **Validation and errors:** none; the component has no external input validation.

`GateScreens.splash` and `ChakraGateProps` are unchanged.

## Data and trust boundaries

No data is persisted, transmitted or owned by this change. The wordmark is static presentation markup bundled with the renderer; it contains no user data, credentials or external references. No trust boundary is crossed.

## Open questions

None.
