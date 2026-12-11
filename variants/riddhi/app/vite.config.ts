import { resolve } from 'node:path'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// A static renderer: Chakra serves it from chakra-app://<id>/ and provides window.chakra / window.electronAPI.
export default defineConfig({
  root: 'src/renderer',
  base: './',
  plugins: [react()],
  resolve: { alias: { '@renderer': resolve(__dirname, 'src/renderer/src') } },
  build: { outDir: resolve(__dirname, 'out/renderer'), emptyOutDir: true }
})
