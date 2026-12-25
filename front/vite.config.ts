/// <reference types="vitest" />
import fs from 'fs';
import { createHash } from 'node:crypto';
import tailwindcss from '@tailwindcss/vite';
import { lezer } from '@lezer/generator/rollup';
import react from '@vitejs/plugin-react';
import path from 'path';
import type { IncomingMessage } from 'http';
import {defineConfig, loadEnv} from 'vite';
import {thirdPartyLicensePlugin} from './scripts/thirdPartyLicensePlugin';
import {pdfjsAssetsPlugin} from './scripts/pdfjsAssetsPlugin';
import {workerManifestPlugin} from './scripts/workerManifestPlugin';

function getNodeModulePackageName(id: string) {
  const normalized = id.replace(/\\/g, '/');
  const nodeModulesMarker = '/node_modules/';
  const startIndex = normalized.lastIndexOf(nodeModulesMarker);
  if (startIndex < 0) {
    return null;
  }

  const packagePath = normalized.slice(startIndex + nodeModulesMarker.length);
  const segments = packagePath.split('/');
  if (segments[0]?.startsWith('@')) {
    return segments.length >= 2 ? `${segments[0]}/${segments[1]}` : segments[0];
  }
  return segments[0] || null;
}

function isMarkdownVendor(packageName: string) {
  return (
    packageName === 'katex'
    || packageName === '@ungap/structured-clone'
    || packageName === 'react-markdown'
    || packageName === 'unified'
    || packageName === 'vfile'
    || packageName === 'bail'
    || packageName === 'devlop'
    || packageName === 'trough'
    || packageName === 'zwitch'
    || packageName === 'is-plain-obj'
    || packageName === 'property-information'
    || packageName === 'space-separated-tokens'
    || packageName === 'comma-separated-tokens'
    || packageName === 'html-url-attributes'
    || packageName === 'decode-named-character-reference'
    || packageName === 'longest-streak'
    || packageName === 'ccount'
    || packageName === 'markdown-table'
    || packageName === 'trim-lines'
    || packageName === 'extend'
    || packageName === 'style-to-object'
    || packageName === 'style-to-js'
    || packageName === 'inline-style-parser'
    || packageName === 'vfile-message'
    || packageName === 'escape-string-regexp'
    || packageName === 'estree-util-is-identifier-name'
    || packageName.startsWith('remark-')
    || packageName.startsWith('rehype-')
    || packageName.startsWith('micromark')
    || packageName.startsWith('mdast-')
    || packageName.startsWith('hast-')
    || packageName.startsWith('unist-')
    || packageName.startsWith('character-entities')
  );
}

function isMarkdownHtmlVendor(packageName: string) {
  return (
    packageName === 'rehype-raw'
    || packageName === 'rehype-sanitize'
    || packageName === 'rehype-katex'
    || packageName === 'hast-util-from-dom'
    || packageName === 'hast-util-from-html'
    || packageName === 'hast-util-from-html-isomorphic'
    || packageName === 'hast-util-raw'
    || packageName === 'hast-util-sanitize'
    || packageName === 'hast-util-from-parse5'
    || packageName === 'hast-util-to-parse5'
    || packageName === 'parse5'
    || packageName === 'web-namespaces'
  );
}

function isMermaidVendor(packageName: string) {
  return (
    packageName === 'mermaid'
    || packageName === '@braintree/sanitize-url'
    || packageName === '@iconify/utils'
    || packageName === '@upsetjs/venn.js'
    || packageName === '@mermaid-js/parser'
    || packageName === 'cytoscape'
    || packageName === 'cytoscape-cose-bilkent'
    || packageName === 'cytoscape-fcose'
    || packageName === 'dagre-d3-es'
    || packageName === 'dayjs'
    || packageName === 'dompurify'
    || packageName === 'khroma'
    || packageName === 'lodash-es'
    || packageName === 'marked'
    || packageName === 'roughjs'
    || packageName === 'stylis'
    || packageName === 'ts-dedent'
    || packageName === 'uuid'
    || packageName === 'd3'
    || packageName.startsWith('d3-')
  );
}

function resolveMermaidVendorChunk(id: string, packageName: string) {
  const normalized = id.replace(/\\/g, '/');

  if (packageName === 'mermaid') {
    if (normalized.includes('/node_modules/mermaid/dist/chunks/')) {
      return undefined;
    }
    return 'mermaid-core-vendor';
  }

  if (packageName === 'd3' || packageName.startsWith('d3-') || packageName === 'dagre-d3-es') {
    return 'mermaid-d3-vendor';
  }

  if (
    packageName === 'cytoscape'
    || packageName === 'cytoscape-cose-bilkent'
    || packageName === 'cytoscape-fcose'
    || packageName === '@upsetjs/venn.js'
  ) {
    return 'mermaid-layout-vendor';
  }

  return 'mermaid-support-vendor';
}

function isEditorVendor(packageName: string) {
  return (
    packageName === '@babel/runtime'
    || packageName === 'codemirror'
    || packageName === 'crelt'
    || packageName === 'style-mod'
    || packageName === 'w3c-keyname'
    || packageName === 'marijn-find-cluster-break'
    || packageName === 'orderedmap'
    || packageName.startsWith('@uiw/')
    || packageName.startsWith('@codemirror/')
    || packageName.startsWith('@lezer/')
  );
}

function isEditorLanguageVendor(packageName: string) {
  return (
    packageName.startsWith('@codemirror/lang-')
    || packageName === '@lezer/css'
    || packageName === '@lezer/html'
    || packageName === '@lezer/javascript'
    || packageName === '@lezer/json'
    || packageName === '@lezer/markdown'
    || packageName === '@lezer/python'
  );
}

function resolveVendorChunk(id: string) {
  const packageName = getNodeModulePackageName(id);
  if (!packageName) {
    return undefined;
  }

  if (packageName === 'react' || packageName === 'react-dom' || packageName === 'scheduler') {
    return 'react-vendor';
  }

  if (packageName === 'lucide-react') {
    return 'icons-vendor';
  }

  if (packageName.startsWith('@xterm/')) {
    return 'terminal-vendor';
  }

  if (isMarkdownHtmlVendor(packageName)) {
    return 'markdown-html-vendor';
  }

  if (isMarkdownVendor(packageName)) {
    return 'markdown-vendor';
  }

  if (
    packageName === 'motion'
    || packageName === 'motion-dom'
    || packageName === 'motion-utils'
    || packageName === 'framer-motion'
  ) {
    return 'motion-vendor';
  }

  if (packageName === 'clsx' || packageName === 'tailwind-merge') {
    return 'ui-vendor';
  }

  return undefined;
}

function normalizeBasePath(value?: string) {
  const raw = String(value || '').trim();
  if (!raw || raw === '/') {
    return '/';
  }
  return `/${raw.replace(/^\/+/, '').replace(/\/+$/, '')}/`;
}

function normalizedPath(value?: string) {
  const raw = String(value || '').trim();
  if (!raw || raw === '/') {
    return '';
  }
  return `/${raw.replace(/^\/+/, '').replace(/\/+$/, '')}`;
}

function outerPublicWebPath(env: Record<string, string>) {
  const webBasePath = normalizedPath(env.WEB_BASE_PATH);
  if (!webBasePath) {
    return '';
  }
  const fixedForwardEnabled = ['1', 'true', 'yes', 'on'].includes(
    String(env.WEB_FIXED_PUBLIC_FORWARD_ENABLED || '').trim().toLowerCase(),
  );
  const publicUrls = [
    env.WEB_PUBLIC_URL,
    ...(fixedForwardEnabled ? [env.WEB_FIXED_PUBLIC_FORWARD_URL] : []),
  ];
  for (const value of publicUrls) {
    try {
      const publicPath = normalizedPath(new URL(String(value || '').trim()).pathname);
      if (publicPath && publicPath !== webBasePath && publicPath.endsWith(webBasePath)) {
        return publicPath;
      }
    } catch {
      continue;
    }
  }
  return '';
}

function requestPathname(req: IncomingMessage) {
  try {
    return new URL(req.url || '/', 'http://localhost').pathname;
  } catch {
    return req.url || '/';
  }
}

export function shouldBypassNodeProxy(req: IncomingMessage, viteBasePath: string) {
  if (!viteBasePath.startsWith('/node/')) {
    return false;
  }
  const base = viteBasePath.replace(/\/+$/, '');
  const pathname = requestPathname(req).replace(/\/+$/, '') || '/';
  if (pathname !== base && !pathname.startsWith(`${base}/`)) {
    return false;
  }
  const innerPath = pathname === base ? '/' : pathname.slice(base.length);
  return ![
    '/api',
    '/terminal',
    '/debug',
    '/lan-chat',
  ].some((prefix) => innerPath === prefix || innerPath.startsWith(`${prefix}/`));
}

export default defineConfig(({mode}) => {
  const repoRoot = path.resolve(__dirname, '..');
  const frontRoot = path.resolve(__dirname, '.');
  const appVersion = fs.readFileSync(path.resolve(repoRoot, 'VERSION'), 'utf-8').trim();
  const env = {
    ...loadEnv(mode, repoRoot, ''),
    ...loadEnv(mode, frontRoot, ''),
  };
  // Tests and mock builds swap in the mock client; production never bundles it.
  const useMockClient = mode === 'test' || loadEnv(mode, frontRoot, 'VITE_').VITE_USE_MOCK === 'true';
  const publicEnv = Object.fromEntries(
    Object.entries(env).filter(([key]) => key.startsWith('VITE_')),
  );
  const publicBuildPath = outerPublicWebPath(env);
  // Build directly against the configured public path so Vite's lazy imports
  // use the same prefix as the initial HTML entry URLs.
  const useRootBuildBase = env.TCB_FRONT_BUILD_ROOT_BASE === '1';
  if (useRootBuildBase) {
    delete publicEnv.VITE_BASE_PATH;
    delete publicEnv.VITE_API_BASE_URL;
  } else if (publicBuildPath) {
    publicEnv.VITE_BASE_PATH = publicBuildPath;
    publicEnv.VITE_API_BASE_URL = publicBuildPath;
  } else if (!publicEnv.VITE_BASE_PATH && env.WEB_BASE_PATH) {
    publicEnv.VITE_BASE_PATH = env.WEB_BASE_PATH;
  }
  if (!useRootBuildBase && !publicEnv.VITE_API_BASE_URL && env.WEB_BASE_PATH) {
    publicEnv.VITE_API_BASE_URL = env.WEB_BASE_PATH;
  }
  const viteBasePath = useRootBuildBase
    ? '/'
    : normalizeBasePath(publicBuildPath || env.VITE_BASE_PATH || env.WEB_BASE_PATH);
  const buildSources: Record<string, string> = {};
  function recordBuildSource(relative: string) {
    const absolute = path.join(repoRoot, relative);
    if (!fs.existsSync(absolute)) return;
    if (fs.statSync(absolute).isDirectory()) {
      for (const name of fs.readdirSync(absolute).sort()) recordBuildSource(`${relative}/${name}`);
    } else {
      buildSources[relative] = createHash('sha256').update(fs.readFileSync(absolute)).digest('hex');
    }
  }
  for (const relative of ['VERSION', 'bot/web/theme_catalog.json', 'bot/web/theme_presets.json', 'front/src', 'front/public',
    'front/scripts', 'front/index.html', 'front/vite.config.ts', 'front/package.json',
    'front/package-lock.json', 'front/tsconfig.json']) recordBuildSource(relative);
  return {
    base: viteBasePath,
    plugins: [react(), tailwindcss(), lezer(), thirdPartyLicensePlugin(frontRoot), pdfjsAssetsPlugin(frontRoot), workerManifestPlugin(), {
      name: 'update-build-info',
      generateBundle() {
        this.emitFile({
          type: 'asset', fileName: 'build-info.json',
          source: JSON.stringify({
            schema_version: 1, version: appVersion, base_path: viteBasePath,
            api_base_url: publicEnv.VITE_API_BASE_URL || '', root_base: useRootBuildBase,
            source_files: buildSources,
          }),
        });
      },
    }],
    test: {
      globals: true,
      environment: 'jsdom',
      setupFiles: ['./src/test/setup.ts'],
      include: ['src/test/**/*.test.ts', 'src/test/**/*.test.tsx'],
      testTimeout: 10000,
    },
    define: {
      'process.env.GEMINI_API_KEY': JSON.stringify(env.GEMINI_API_KEY),
      __PUBLIC_ENV__: JSON.stringify(publicEnv),
      __APP_VERSION__: JSON.stringify(appVersion),
    },
    resolve: {
      alias: [
        { find: '@', replacement: path.resolve(__dirname, '.') },
        ...(useMockClient
          ? [{ find: /^\.\/webBotClientFactory$/, replacement: path.resolve(__dirname, 'src/app/webBotClientFactory.mock.ts') }]
          : []),
      ],
    },
    build: {
      outDir: process.env.TCB_FRONT_DIST_DIR || 'dist',
      // Vite's default 'modules' target includes es2020/firefox78, so esbuild lowers `||=`.
      // Lowering plus minify turns xterm's `let r; f(r ||= {})` into `f(void 0||(n={}))`,
      // an undeclared write that throws in requestMode and freezes the terminal on DECRQM.
      target: ['es2021', 'edge88', 'firefox79', 'chrome87', 'safari14'],
      manifest: true,
      chunkSizeWarningLimit: 650,
      modulePreload: {
        resolveDependencies(_filename, dependencies) {
          return dependencies.filter((dependency) => !dependency.includes('markdown-html-vendor-'));
        },
      },
      rollupOptions: {
        onwarn(warning, defaultHandler) {
          if (warning.code === 'CIRCULAR_DEPENDENCY') {
            const cycleIds = Array.isArray(warning.ids) ? warning.ids : [];
            const thirdPartyOnly = cycleIds.length > 0
              ? cycleIds.every((id) => id.replace(/\\/g, '/').includes('/node_modules/'))
              : String(warning.message || '').split(' -> ').every((id) => id.replace(/\\/g, '/').includes('node_modules/'));
            if (thirdPartyOnly) {
              return;
            }
            throw new Error(`Circular dependency: ${warning.message}`);
          }
          defaultHandler(warning);
        },
        output: {
          manualChunks(id) {
            const normalized = id.replace(/\\/g, '/');
            if (normalized.endsWith('/bot/web/theme_catalog.json')) {
              return 'theme-catalog';
            }
            if (
              normalized.endsWith('/src/workbench/useCodexVoiceSession.ts')
              || normalized.endsWith('/src/components/CodexVoiceBar.tsx')
            ) {
              return 'voice-runtime';
            }
            return resolveVendorChunk(id);
          },
        },
      },
    },
    server: {
      host: '0.0.0.0',
      port: 3000,
      // HMR is disabled in AI Studio via DISABLE_HMR env var.
      // Do not modifyâfile watching is disabled to prevent flickering during agent edits.
      hmr: process.env.DISABLE_HMR !== 'true',
      proxy: {
        '/api': {
          target: 'http://127.0.0.1:8765',
          changeOrigin: true,
          ws: true,
        },
        '/terminal': {
          target: 'http://127.0.0.1:8765',
          changeOrigin: true,
          ws: true,
        },
        '/debug': {
          target: 'http://127.0.0.1:8765',
          changeOrigin: true,
          ws: true,
        },
        '/lan-chat': {
          target: 'http://127.0.0.1:8765',
          changeOrigin: true,
          ws: true,
        },
        '/node': {
          target: 'http://127.0.0.1:8765',
          changeOrigin: true,
          ws: true,
          bypass(req) {
            return shouldBypassNodeProxy(req, viteBasePath) ? req.url : undefined;
          },
        },
      },
    },
  };
});
