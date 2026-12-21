import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import react from '@vitejs/plugin-react';
import { defineConfig, type Plugin } from 'vite';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DATA_SOURCE_PATH = path.resolve(__dirname, '../docs/data/dashboard.json');
const DIST_DATA_RELATIVE = path.join('data', 'dashboard.json');

function dashboardDataPlugin(): Plugin {
  let outDir = path.resolve(__dirname, 'dist');

  return {
    name: 'coc-dashboard-data-plugin',
    configResolved(config) {
      outDir = path.resolve(config.root, config.build.outDir);
    },
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const cleanUrl = (req.url ?? '').split('?')[0];
        if (!cleanUrl.endsWith('/data/dashboard.json')) {
          next();
          return;
        }
        if (!fs.existsSync(DATA_SOURCE_PATH)) {
          res.statusCode = 404;
          res.end('dashboard.json not found');
          return;
        }
        res.setHeader('Content-Type', 'application/json; charset=utf-8');
        res.setHeader('Cache-Control', 'no-cache');
        fs.createReadStream(DATA_SOURCE_PATH).pipe(res);
      });
    },
    closeBundle() {
      if (!fs.existsSync(DATA_SOURCE_PATH)) {
        throw new Error(`Fonte de dados ausente: ${DATA_SOURCE_PATH}`);
      }
      const raw = fs.readFileSync(DATA_SOURCE_PATH, 'utf-8');
      const parsed = JSON.parse(raw) as { schema_version?: string };
      if (!parsed || typeof parsed !== 'object' || !parsed.schema_version) {
        throw new Error(`JSON inválido em ${DATA_SOURCE_PATH}: schema_version ausente.`);
      }
      const targetPath = path.join(outDir, DIST_DATA_RELATIVE);
      fs.mkdirSync(path.dirname(targetPath), { recursive: true });
      fs.writeFileSync(targetPath, raw, 'utf-8');
    },
  };
}

export default defineConfig({
  base: './',
  plugins: [react(), dashboardDataPlugin()],
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    sourcemap: false,
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
  },
  preview: {
    host: '127.0.0.1',
    port: 4173,
    strictPort: true,
  },
});
