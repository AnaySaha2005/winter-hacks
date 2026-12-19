import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode, command, isPreview }) => {
  const env = loadEnv(mode, '.', ['MYAPP_', 'VITE_BACKEND_', 'VITE_AWS_LOCATION_'])
  const target = env.MYAPP_BACKEND_URL?.trim() || (command === 'serve' && !isPreview ? 'http://127.0.0.1:3001' : undefined)
  if (target) {
    const url = new URL(target)
    const localHttp = url.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)
    if ((!localHttp && url.protocol !== 'https:') || url.username || url.password || url.pathname !== '/' || url.search || url.hash) {
      throw new Error('MYAPP_BACKEND_URL must be an HTTPS origin or a local HTTP origin, without credentials or a path.')
    }
  }

  const backendEnabled = Boolean(target) || env.VITE_BACKEND_ENABLED === 'true'
  const proxy = target ? { '/backend': target } : undefined
  const region = env.VITE_AWS_LOCATION_REGION?.trim()
  const apiKey = env.VITE_AWS_LOCATION_API_KEY?.trim()
  const locationConfig = backendEnabled && region && /^[a-z]{2}(?:-[a-z0-9]+)+-\d+$/.test(region)
    && apiKey?.startsWith('v1.public.') ? { region, apiKey } : null

  return {
    plugins: [react()],
    envPrefix: [],
    define: {
      __MYAPP_BACKEND_ENABLED__: JSON.stringify(backendEnabled),
      __MYAPP_AWS_LOCATION_CONFIG__: JSON.stringify(locationConfig),
    },
    server: { port: 5173, strictPort: true, proxy },
    preview: { proxy },
  }
})
