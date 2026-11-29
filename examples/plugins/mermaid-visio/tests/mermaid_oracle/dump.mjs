// Regenerates the Mermaid oracle fixtures used by test_flowchart_syntax.py.
//
//   node examples/plugins/mermaid-visio/tests/mermaid_oracle/dump.mjs           # rewrite expected/*.json
//   node examples/plugins/mermaid-visio/tests/mermaid_oracle/dump.mjs --stdin   # print one diagram's JSON
//
// Mermaid, marked and jsdom are resolved from the repository's front/node_modules,
// so the expectations follow the exact Mermaid version the Markdown preview uses.
import { readdirSync, readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(here, '../../../../..');
const frontModules = join(repoRoot, 'front', 'node_modules');
const require = createRequire(join(frontModules, 'mermaid', 'package.json'));

const { JSDOM } = require('jsdom');
const dom = new JSDOM('<!doctype html><html><body></body></html>');
globalThis.window = dom.window;
globalThis.document = dom.window.document;

const { marked } = await import(pathToFileURL(require.resolve('marked')).href);
const mermaidVersion = JSON.parse(readFileSync(join(frontModules, 'mermaid', 'package.json'), 'utf8')).version;
const { default: mermaid } = await import(
  pathToFileURL(join(frontModules, 'mermaid', 'dist', 'mermaid.core.mjs')).href
);
mermaid.initialize({ startOnLoad: false });

// Mermaid's own label pipeline (labelHelper -> createText with htmlLabels), reduced
// to the text a reader sees: <br> becomes a line break, HTML is decoded and dropped.
function markdownToHTML(markdown) {
  const output = (node) => {
    switch (node.type) {
      case 'text':
        return node.text.replace(/\n */g, '<br/>');
      case 'strong':
        return `<strong>${node.tokens?.map(output).join('')}</strong>`;
      case 'em':
        return `<em>${node.tokens?.map(output).join('')}</em>`;
      case 'paragraph':
        return `<p>${node.tokens?.map(output).join('')}</p>`;
      case 'space':
        return '';
      case 'html':
      case 'escape':
        return node.text;
      default:
        return node.raw;
    }
  };
  return marked.lexer(markdown).map(output).join('');
}

function nonMarkdownToHTML(text) {
  return text ? `<p>${text.replace(/\\n|\n/g, '<br />')}</p>` : '';
}

function decodeEntities(text) {
  return text.replace(/ﬂ°°/g, '&#').replace(/ﬂ°/g, '&').replace(/¶ß/g, ';');
}

function displayText(text, labelType) {
  if (text === undefined || text === null) {
    return '';
  }
  const decoded = decodeEntities(String(text));
  const html = labelType === 'markdown' ? markdownToHTML(decoded) : nonMarkdownToHTML(decoded);
  const element = document.createElement('div');
  element.innerHTML = html.replace(/<br\s*\/?>/gi, '\n');
  return element.textContent
    .split('\n')
    .map((line) => line.replace(/\s+/g, ' ').trim())
    .join('\n')
    .trim();
}

// Mermaid's styles2Map: later entries win, the value is the text between the first two colons.
function resolveStyles(styles) {
  const result = {};
  for (const style of styles) {
    const [key, value] = style.split(':');
    if (value === undefined || !key.trim()) {
      continue;
    }
    result[key.trim()] = value.trim();
  }
  return result;
}

async function dump(code) {
  let diagram;
  try {
    diagram = await mermaid.mermaidAPI.getDiagramFromText(code);
  } catch (error) {
    return { mermaid: mermaidVersion, error: String(error?.message ?? error).split('\n')[0] };
  }
  if (diagram.type !== 'flowchart-v2' && diagram.type !== 'flowchart') {
    return { mermaid: mermaidVersion, error: `diagram type ${diagram.type}` };
  }
  const db = diagram.db;
  const data = db.getData();
  const dataNodes = new Map(data.nodes.map((node) => [node.id, node]));
  const subgraphs = db.getSubGraphs();
  const groupIds = new Set(subgraphs.map((sg) => sg.id));

  const nodes = [...db.getVertices().values()].map((vertex) => {
    const node = dataNodes.get(vertex.id);
    return {
      id: vertex.id,
      label: displayText(vertex.text, vertex.labelType),
      shape: groupIds.has(vertex.id) ? 'subgraph' : node.shape,
      style: resolveStyles([...(node.cssCompiledStyles ?? []), ...(node.cssStyles ?? [])]),
    };
  });
  const edges = data.edges.map((edge) => ({
    start: edge.start,
    end: edge.end,
    label: displayText(edge.label, edge.labelType),
    stroke: edge.pattern,
    arrow_start: edge.arrowTypeStart,
    arrow_end: edge.arrowTypeEnd,
    length: edge.minlen,
    style: resolveStyles([...(edge.cssCompiledStyles ?? []), ...(edge.style ?? [])]),
  }));
  const groups = subgraphs.map((sg) => {
    const node = dataNodes.get(sg.id);
    return {
      id: sg.id,
      title: displayText(sg.title, sg.labelType),
      nodes: [...sg.nodes],
      parent: node?.parentId ?? '',
      dir: sg.dir ?? '',
      style: resolveStyles([...(node?.cssCompiledStyles ?? []), ...(node?.cssStyles ?? [])]),
    };
  });
  return { mermaid: mermaidVersion, direction: db.getDirection(), nodes, edges, subgraphs: groups };
}

function stable(value) {
  return JSON.stringify(value, null, 2) + '\n';
}

if (process.argv.includes('--stdin')) {
  process.stdout.write(stable(await dump(readFileSync(0, 'utf8'))));
} else {
  const casesDir = join(here, 'cases');
  const expectedDir = join(here, 'expected');
  mkdirSync(expectedDir, { recursive: true });
  const names = readdirSync(casesDir).filter((name) => name.endsWith('.mmd')).sort();
  for (const name of names) {
    const result = await dump(readFileSync(join(casesDir, name), 'utf8'));
    writeFileSync(join(expectedDir, name.replace(/\.mmd$/, '.json')), stable(result));
  }
  process.stdout.write(`wrote ${names.length} expectations with mermaid ${mermaidVersion}\n`);
}
