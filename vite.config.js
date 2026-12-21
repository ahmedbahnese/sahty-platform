import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'path'
import { fileURLToPath } from 'url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))

// Production is live: it connects to the Supabase database via the Flask API.
// Only the deploy/vercel-python-311 preview keeps the static-only landing.
const isSahtyStaticPreview =
  process.env.VERCEL_ENV === 'preview' &&
  process.env.VERCEL_GIT_COMMIT_REF === 'deploy/vercel-python-311'

// Emits dist/precache-manifest.json listing every built JS/CSS file so the
// service worker precaches the WHOLE site (every page, admin and English
// dictionary included) at install/first open: the installed app on phone
// or desktop opens any page instantly and offline. Only code is cached —
// never patient data (the worker keeps every private API network-only).
const precacheManifest = {
  name: 'sahty-precache-manifest',
  generateBundle(_options, bundle) {
    const files = Object.keys(bundle)
      .filter(file => /\.(js|css)$/.test(file))
      .map(file => `/${file}`)
      .sort()
    this.emitFile({
      type: 'asset',
      fileName: 'precache-manifest.json',
      source: JSON.stringify({ files }),
    })
  },
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss(), precacheManifest],
  define: {
    'import.meta.env.VITE_SAHTY_STATIC_PREVIEW': JSON.stringify(isSahtyStaticPreview ? 'true' : 'false'),
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          'react-vendor': ['react', 'react-dom', 'react-router-dom'],
        },
      },
    },
  },
  server: {
    host: '0.0.0.0',
    port: 5000,
    allowedHosts: true,
    watch: {
      ignored: [
        '**/node_modules/**',
        '**/*.log',
        '**/*.pyc',
        '**/__pycache__/**',
        '**/src/database/*.db',
      ]
    },
    proxy: {
      '/api': {
        target: process.env.API_URL || 'http://localhost:5001',
        changeOrigin: true,
        secure: false,
      }
    }
  }
})
