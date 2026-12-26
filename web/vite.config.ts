import { readFileSync } from 'node:fs'
import { defineConfig, type ViteDevServer } from 'vite'
import vue from '@vitejs/plugin-vue'

// 图集的批次与 SQLite 一起留在 outputs/atlas。原有的静态发布方式仍共用这一套前端。
export default defineConfig(({ mode }) => {
  const atlas = mode === 'atlas'
  const support = ['vendor/echarts.min.js', 'favicon.png', 'licenses/echarts/LICENSE',
    'licenses/echarts/NOTICE', 'licenses/echarts/licenses/LICENSE-d3']
  return {
    plugins: [vue(), ...(atlas ? [{
      name: 'atlas-public-files',
      configureServer(server: ViteDevServer) {
        server.middlewares.use((req, res, next) => {
          const path = req.url?.split('?')[0].slice(1)
          if (!path || !support.includes(path)) return next()
          res.setHeader('Content-Type', path.endsWith('.js') ? 'text/javascript' :
            path.endsWith('.png') ? 'image/png' : 'text/plain; charset=utf-8')
          res.end(readFileSync('public/' + path))
        })
      },
      generateBundle(this: import('rollup').PluginContext) {
        for (const fileName of support) {
          this.emitFile({ type: 'asset', fileName, source: readFileSync('public/' + fileName) })
        }
      },
    }] : [])],
    publicDir: atlas ? false : 'public',
    build: atlas ? { outDir: '../outputs/atlas/site', emptyOutDir: true } : {},
    server: {
      port: 5173,
      strictPort: atlas,
      watch: atlas ? { ignored: ['**/public/api/**'] } : undefined,
      proxy: { [atlas ? '/api/v1/' : '/api/v1/analysis']: 'http://127.0.0.1:8765' },
    },
  }
})
