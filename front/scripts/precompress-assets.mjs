import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {promisify} from 'node:util';
import {brotliCompress, constants, gzip} from 'node:zlib';

const brotliCompressAsync = promisify(brotliCompress);
const gzipAsync = promisify(gzip);
const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const distRoot = path.resolve(scriptDir, '..', process.env.TCB_FRONT_DIST_DIR || 'dist');
const manifestPath = path.join(distRoot, '.vite', 'manifest.json');

// Text-like build output worth serving as .br/.gz sidecars (aiohttp picks them up itself).
// Keep this selection identical in scripts/verify-build-assets.mjs.
const MANIFEST_COMPRESSIBLE = /\.(?:js|mjs|css|svg|json|wasm)$/i;
// PDF.js decoders copied by scripts/pdfjsAssetsPlugin.ts: WebAssembly and their JS fallbacks.
const PDFJS_WASM_DIR = 'assets/pdfjs/wasm';
const PDFJS_WASM_COMPRESSIBLE = /\.(?:wasm|js)$/i;

async function collectCompressibleAssets(manifest) {
  const files = new Set();
  for (const entry of Object.values(manifest)) {
    if (!entry || typeof entry !== 'object') {
      continue;
    }
    const candidates = [
      entry.file,
      ...(Array.isArray(entry.css) ? entry.css : []),
      ...(Array.isArray(entry.assets) ? entry.assets : []),
    ];
    for (const candidate of candidates) {
      if (typeof candidate === 'string' && MANIFEST_COMPRESSIBLE.test(candidate)) {
        files.add(candidate);
      }
    }
  }
  let wasmNames = [];
  try {
    wasmNames = await fs.readdir(path.join(distRoot, PDFJS_WASM_DIR));
  } catch (error) {
    if (error?.code !== 'ENOENT') {
      throw error;
    }
  }
  for (const name of wasmNames) {
    if (PDFJS_WASM_COMPRESSIBLE.test(name)) {
      files.add(`${PDFJS_WASM_DIR}/${name}`);
    }
  }
  return [...files].sort();
}

function resolveDistAsset(relativePath) {
  const absolutePath = path.resolve(distRoot, relativePath);
  if (!absolutePath.startsWith(`${distRoot}${path.sep}`)) {
    throw new Error(`Vite manifest 含越界资源路径: ${relativePath}`);
  }
  return absolutePath;
}

const manifest = JSON.parse(await fs.readFile(manifestPath, 'utf8'));
const assetFiles = await collectCompressibleAssets(manifest);
if (assetFiles.length === 0) {
  throw new Error('Vite manifest 未列出可预压缩的 JS/CSS 资源。');
}

for (const relativePath of assetFiles) {
  const sourcePath = resolveDistAsset(relativePath);
  const source = await fs.readFile(sourcePath);
  const [brotli, gzipped] = await Promise.all([
    brotliCompressAsync(source, {
      params: {[constants.BROTLI_PARAM_QUALITY]: 11},
    }),
    gzipAsync(source, {level: constants.Z_BEST_COMPRESSION}),
  ]);
  await Promise.all([
    fs.writeFile(`${sourcePath}.br`, brotli),
    fs.writeFile(`${sourcePath}.gz`, gzipped),
  ]);
}

console.log(`已为 ${assetFiles.length} 个 Vite 构建资源生成 Brotli 和 gzip 副本。`);
