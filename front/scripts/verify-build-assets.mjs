import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const frontRoot = path.resolve(scriptDir, '..');
const distRoot = path.resolve(frontRoot, process.env.TCB_FRONT_DIST_DIR || 'dist');
const indexPath = path.join(distRoot, 'index.html');
const thirdPartyLicensesPath = path.join(distRoot, 'THIRD_PARTY_LICENSES.txt');
const manifestPath = path.join(distRoot, '.vite', 'manifest.json');

if (!fs.existsSync(indexPath)) {
  console.error('缺少 front/dist/index.html，请先构建前端。');
  process.exit(1);
}

if (!fs.existsSync(thirdPartyLicensesPath)) {
  console.error('缺少 front/dist/THIRD_PARTY_LICENSES.txt，请重新构建前端。');
  process.exit(1);
}

if (!fs.existsSync(manifestPath)) {
  console.error('缺少 front/dist/.vite/manifest.json，请重新构建前端。');
  process.exit(1);
}
const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
// Same selection as scripts/precompress-assets.mjs.
const MANIFEST_COMPRESSIBLE = /\.(?:js|mjs|css|svg|json|wasm)$/i;
const PDFJS_WASM_DIR = 'assets/pdfjs/wasm';
const PDFJS_WASM_COMPRESSIBLE = /\.(?:wasm|js)$/i;
const compressedAssets = new Set();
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
      compressedAssets.add(candidate);
    }
  }
}
const pdfjsWasmRoot = path.join(distRoot, PDFJS_WASM_DIR);
if (fs.existsSync(pdfjsWasmRoot)) {
  for (const name of fs.readdirSync(pdfjsWasmRoot)) {
    if (PDFJS_WASM_COMPRESSIBLE.test(name)) {
      compressedAssets.add(`${PDFJS_WASM_DIR}/${name}`);
    }
  }
}
if (compressedAssets.size === 0) {
  console.error('Vite manifest 未列出可验证的预压缩资源。');
  process.exit(1);
}
for (const relativePath of compressedAssets) {
  const assetPath = path.resolve(distRoot, relativePath);
  for (const candidatePath of [assetPath, `${assetPath}.br`, `${assetPath}.gz`]) {
    if (!fs.existsSync(candidatePath) || !fs.statSync(candidatePath).isFile()) {
      console.error(`缺少 Vite 构建资源或预压缩副本: ${path.relative(frontRoot, candidatePath)}`);
      process.exit(1);
    }
  }
}
const thirdPartyLicenses = fs.readFileSync(thirdPartyLicensesPath, 'utf8');
if (!thirdPartyLicenses.startsWith('ORBIT SAFE CLAW - FRONTEND THIRD-PARTY LICENSES\n')
  || !/^Packages: [1-9][0-9]*$/m.test(thirdPartyLicenses)) {
  console.error('front/dist/THIRD_PARTY_LICENSES.txt 内容无效，请重新构建前端。');
  process.exit(1);
}

const indexHtml = fs.readFileSync(indexPath, 'utf8');
const pollutedAssetPattern = /(?:src|href)="\/node\/[^"'<> \t\r\n]*\/assets\//g;
const matches = [...new Set(indexHtml.match(pollutedAssetPattern) || [])];

if (matches.length > 0) {
  console.error('front/dist/index.html 含本机 /node/.../assets/ 前缀：');
  for (const match of matches.slice(0, 10)) {
    console.error(`- ${match}`);
  }
  process.exit(1);
}
