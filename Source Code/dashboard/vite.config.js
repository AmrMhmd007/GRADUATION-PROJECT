import fs from 'node:fs'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Optional HTTPS for the dev server: phone browsers only allow camera access (Face ID
// enrollment) on https:// pages. Set both variables to a certificate + key (e.g. from
// mkcert); when unset, behaviour is unchanged (plain http).
const httpsCert = process.env.VITE_DEV_HTTPS_CERT
const httpsKey = process.env.VITE_DEV_HTTPS_KEY

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // Bind to every network interface, not just localhost — this is what
    // lets a TA's phone on the same Wi-Fi/campus network open the dashboard
    // at http://<this-mac's-lan-ip>:5173 instead of only working on this
    // machine. Combined with client.js's runtime API-host detection, no
    // per-device config is needed.
    host: true,
    // Lets the dev server answer when reached through a tunnel hostname (e.g. *.trycloudflare.com).
    allowedHosts: ['.trycloudflare.com', 'localhost', '.local'],
    // Same-origin API for https dev (see VITE_USE_PROXY in src/api/client.js); harmless otherwise.
    proxy: { '/api': 'http://127.0.0.1:8000', '/media': 'http://127.0.0.1:8000' },
    ...(httpsCert && httpsKey ? { https: { cert: fs.readFileSync(httpsCert), key: fs.readFileSync(httpsKey) } } : {}),
  },
})
