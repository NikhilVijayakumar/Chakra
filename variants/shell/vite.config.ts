import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The window UI: loaded by Chakra's Electron window from a file, with window.chakra from Chakra's preload.
// Chakra's UI package is linked from its folder, so React and MUI must resolve to this app's single copy.
export default defineConfig({
  root: 'src/renderer',
  base: './',
  plugins: [react()],
  resolve: { dedupe: ['react', 'react-dom', '@mui/material', '@emotion/react', '@emotion/styled', '@nikhilvijayakumar/prati'] },
  // Chakra's UI package is CommonJS and lives outside node_modules once linked: have Vite convert it too.
  build: { outDir: '../../out/renderer', emptyOutDir: true, commonjsOptions: { include: [/dist-lib/, /node_modules/] } }
})
