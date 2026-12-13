import * as esbuild from '/opt/npm-tools/node_modules/esbuild/lib/main.js'
const noCache = { name: 'nocache', setup(b) {
  b.onResolve({ filter: /socialReadCache$/ }, () => ({ path: '/home/claude/harness/identity-cache.js' }))
  b.onResolve({ filter: /^axios$/ }, () => ({ path: '/home/claude/harness/axios-stub.js' }))
} }
await esbuild.build({ entryPoints: ['src/home-preview.jsx'], bundle: true, outdir: 'out-nocache', loader: { '.js': 'jsx', '.woff2': 'file', '.woff': 'file', '.svg': 'file', '.png': 'file' }, jsx: 'automatic', nodePaths: ['/opt/npm-tools/node_modules'], plugins: [noCache], define: { 'import.meta.env.BASE_URL': '"/"', 'import.meta.env.VITE_API_URL': '""', 'import.meta.env.DEV': 'false', 'import.meta.env.MODE': '"harness"' }, logLevel: 'warning' })
