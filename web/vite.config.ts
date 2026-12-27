import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Two separate builds, so the public listener never serves staff code.
export default defineConfig(({ mode }) => ({
  root: `sites/${mode}`,
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': fileURLToPath(new URL('./sites/office', import.meta.url)) } },
  build: { outDir: `../../dist/${mode}`, emptyOutDir: true },
}))
