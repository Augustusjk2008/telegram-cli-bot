// Edit single entries of a DeepSeek Harness patch file (cordis.patch.yml) in place.
//
// Reads one JSON request from stdin and writes one JSON answer to stdout. Files are left to the
// caller: the request carries the text and the answer returns the new text. Only the lines of
// the edited value change, so comments and hand-made layout elsewhere stay as they are, and the
// result is parsed again and compared with the expected data before it is returned.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";
import { isDeepStrictEqual } from "node:util";

const INLINE = "文件使用了行内写法，请改为每行一项";

const request = JSON.parse(readFileSync(0, "utf8"));
const yaml = await loadYaml(request.entry);

try {
  process.stdout.write(JSON.stringify(run(request)));
} catch (error) {
  // Parser messages quote the file, which may hold secrets, so only positions are passed on.
  const line = error?.linePos?.[0]?.line;
  const message = error instanceof PatchError ? error.message : line ? `第 ${line} 行不是有效的 YAML` : "无法解析 YAML";
  process.stdout.write(JSON.stringify({ error: message }));
}

async function loadYaml(entry) {
  const require = createRequire(pathToFileURL(entry));
  const bases = [require];
  try {
    bases.push(createRequire(pathToFileURL(require.resolve("@deepseek-ai/dsh-app-boot"))));
  } catch {
    // Older layouts resolve every dependency from the entry itself.
  }
  for (const base of bases) {
    try {
      const module = await import(pathToFileURL(base.resolve("yaml")));
      return module.parseDocument ? module : module.default;
    } catch {
      // Try the next place.
    }
  }
  process.stdout.write(JSON.stringify({ error: "未找到 DeepSeek Harness 自带的 YAML 组件" }));
  process.exit(0);
}

function PatchError(message) {
  this.message = message;
}

function run({ text, edits = [], describe = [] }) {
  // Lines that end like on Windows get company of the same kind; a file that mixes both stays as it is.
  const windows = text.includes("\r\n") && !/(^|[^\r])\n/.test(text);
  let current = windows ? text.replaceAll("\r\n", "\n") : text;
  for (const edit of edits) current = apply(current, edit);
  const root = parse(current).toJS() ?? [];
  const entries = {};
  for (const id of describe) {
    const row = findLast(root, (item) => item?.id === id && item.config !== undefined);
    if (row) entries[id] = row.config;
  }
  return { text: windows ? current.replaceAll("\n", "\r\n") : current, entries };
}

function parse(text) {
  const document = yaml.parseDocument(text, { prettyErrors: true, keepSourceTokens: true });
  if (document.errors.length) throw document.errors[0];
  if (document.contents !== null && !yaml.isSeq(document.contents)) {
    if (!(yaml.isScalar(document.contents) && document.contents.value === null)) {
      throw new PatchError("文件最外层必须是列表");
    }
  }
  return document;
}

function apply(text, edit) {
  const document = parse(text);
  const before = document.toJS() ?? [];
  const expected = expectedAfter(structuredClone(before), edit);
  if (expected === undefined) return text;
  const result = change(text, document, edit);
  if (!isDeepStrictEqual(parse(result).toJS() ?? [], expected)) throw new PatchError("无法安全地修改该配置文件");
  return result;
}

// The data the file must hold afterwards; undefined when there is nothing to do.
function expectedAfter(root, { op, id, path, value }) {
  let row = findLast(root, (item) => item?.id === id && item.config !== undefined);
  if (!row) {
    if (op === "delete") return undefined;
    row = { id, config: {} };
    root.push(row);
  }
  if (row.config === null) row.config = {};
  let target = row.config;
  const holders = [[row, "config"]];
  for (const key of path.slice(0, -1)) {
    if (target[key] === undefined || target[key] === null) {
      if (op === "delete") return undefined;
      target[key] = {};
    }
    holders.push([target, key]);
    target = target[key];
    // Only the rows of a last list can be named, by their id: the models of a service.
    if (typeof target !== "object" || (Array.isArray(target) && holders.length < path.length)) throw new PatchError(`${key} 不是映射`);
  }
  const last = path.at(-1);
  if (Array.isArray(target)) {
    if (isDeepStrictEqual(target.find((item) => item?.id === last), value)) return undefined;
    setRow(target, last, value);
    return root;
  }
  if (op === "delete") {
    if (!(last in target)) return undefined;
    delete target[last];
    // Mappings that held nothing else go as well, and so does an entry left with its name only.
    for (const [holder, key] of holders.reverse()) if (isEmpty(holder[key])) delete holder[key];
    if (Object.keys(row).length === 1) root.splice(root.indexOf(row), 1);
  } else {
    if (isDeepStrictEqual(target[last], value)) return undefined;
    target[last] = value;
  }
  return root;
}

function isEmpty(value) {
  return typeof value === "object" && value !== null && !Array.isArray(value) && Object.keys(value).length === 0;
}

function change(text, document, edit) {
  const { op, id, path, value } = edit;
  const root = document.contents;
  const rows = yaml.isSeq(root) ? root.items : [];
  const row = findLast(rows, (item) => yaml.isMap(item) && item.get("id") === id && item.has("config"));
  if (!row) return appendRow(text, root, { id, config: nest(path, value) });
  const steps = ["config", ...path];
  if (op === "delete") return remove(text, document, row, steps);

  let node = row;
  for (let depth = 0; depth < steps.length; depth += 1) {
    const pair = node.items.find((item) => keyOf(item) === steps[depth]);
    const lastStep = depth === steps.length - 1;
    if (!pair) return insertPair(text, node, steps[depth], lastStep ? value : nest(steps.slice(depth + 1), value));
    if (lastStep) return replacePair(text, node, pair, value);
    if (yaml.isAlias(pair.value)) throw new PatchError(`${steps[depth]} 使用了 YAML 引用`);
    if (yaml.isSeq(pair.value) && !pair.value.flow) return changeListRow(text, pair.value, steps.at(-1), value);
    if (!yaml.isCollection(pair.value) || pair.value.flow) {
      return replacePair(text, node, pair, changeInline(text, document, pair.value, steps.slice(depth + 1), value));
    }
    node = pair.value;
  }
  throw new PatchError("无法定位配置项");
}

// Add, replace or, without a value, delete one row of a list.
function changeListRow(text, list, id, value) {
  const block = value === undefined ? "" : render([value], column(text, dashOf(list, 0)));
  const index = rowIndex(list, id);
  if (index < 0) return insertLines(text, lineEnd(text, list), block);
  return text.slice(0, rowStart(text, list, index)) + block + text.slice(lineEnd(text, list.items[index]));
}

// The new form of an empty, an inline or an emptied value: a block with the comments that were inside.
function changeInline(text, document, source, path, value) {
  const node = yaml.isCollection(source) ? source.clone() : document.createNode({});
  setNode(document, node, path, value);
  // Of the comments around it only one on its last line is replaced with it; those below stay where they are.
  const isBlock = yaml.isCollection(source) && !source.flow;
  node.comment = isBlock || !source ? undefined : /^[^\n]*?#(.*)/.exec(text.slice(source.range[1]))?.[1];
  return node;
}

function setNode(document, node, [key, ...rest], value) {
  if (yaml.isSeq(node)) {
    const index = rowIndex(node, key);
    node.items.splice(index < 0 ? node.items.length : index, index < 0 ? 0 : 1, ...(value === undefined ? [] : [document.createNode(value)]));
  } else if (rest.length) {
    if (!yaml.isCollection(node.get(key, true))) node.set(key, document.createNode({}));
    const child = node.get(key, true);
    setNode(document, child, rest, value);
    if (value === undefined && yaml.isMap(child) && !child.items.length) node.delete(key);
  } else if (value === undefined) {
    node.delete(key);
  } else {
    node.set(key, document.createNode(value));
  }
  node.flow = !node.items.length;
}

function rowIndex(list, id) {
  return list.items.findIndex((item) => yaml.isMap(item) && item.get("id") === id);
}

// Where the dash of a row stands. Its content can begin on a later line, below a comment.
function dashOf(list, index) {
  const dashes = list.srcToken.items.flatMap((item) => item.start.filter((token) => token.type === "seq-item-ind"));
  return dashes[index].offset;
}

function rowStart(text, list, index) {
  const dash = dashOf(list, index);
  const lineStart = text.lastIndexOf("\n", dash) + 1;
  if (text.slice(lineStart, dash).trim()) throw new PatchError("无法定位配置项");
  return lineStart;
}

// Delete a value together with the mappings and the list entry that hold nothing else.
function remove(text, document, row, steps) {
  const chain = [];
  let node = row;
  for (const step of steps) {
    const pair = node.items.find((item) => keyOf(item) === step);
    if (!pair) throw new PatchError("无法定位配置项");
    if (yaml.isAlias(pair.value)) throw new PatchError(`${step} 使用了 YAML 引用`);
    chain.push([node, pair]);
    if (chain.length === steps.length) break;
    if (!yaml.isCollection(pair.value)) throw new PatchError("无法定位配置项");
    const isList = yaml.isSeq(pair.value);
    if (isList && !pair.value.flow && pair.value.items.length > 1) return changeListRow(text, pair.value, steps.at(-1));
    if (pair.value.flow || isList) {
      const rest = changeInline(text, document, pair.value, steps.slice(chain.length));
      if (isList || rest.items.length) return replacePair(text, node, pair, rest);
      break;
    }
    node = pair.value;
  }
  while (chain.length > 1 && chain.at(-1)[0].items.length === 1) chain.pop();
  const [map, pair] = chain.at(-1);
  if (chain.length === 1 && map.items.length === 2 && map.has("id")) return deleteRow(text, document.contents, map);
  return deletePair(text, map, pair);
}

function deleteRow(text, root, row) {
  const start = rowStart(text, root, root.items.indexOf(row));
  // The Harness writes an empty list itself; a file without any would not be a list.
  return text.slice(0, start) + (root.items.length === 1 ? "[]\n" : "") + text.slice(lineEnd(text, row));
}

function keyOf(pair) {
  return yaml.isScalar(pair.key) ? String(pair.key.value) : undefined;
}

function nest(path, value) {
  return path.reduceRight((inner, key) => ({ [key]: inner }), value);
}

// Put a row in place of the one with its id or, without a value, take that one out.
function setRow(rows, id, value) {
  const index = rows.findIndex((item) => item?.id === id);
  rows.splice(index < 0 ? rows.length : index, index < 0 ? 0 : 1, ...(value === undefined ? [] : [value]));
}

// End of the last line that holds content of this node, including a comment on that line.
function lineEnd(text, node, fallback) {
  const end = contentEnd(node, fallback);
  if (end > 0 && text[end - 1] === "\n") return end;
  const newline = text.indexOf("\n", end);
  return newline < 0 ? text.length : newline + 1;
}

function contentEnd(node, fallback) {
  if (!node) return fallback;
  if (yaml.isMap(node) && !node.flow && node.items.length) {
    const pair = node.items.at(-1);
    return contentEnd(pair.value, pair.key.range[1]);
  }
  if (yaml.isSeq(node) && !node.flow && node.items.length) return contentEnd(node.items.at(-1), node.range[1]);
  return node.range[1];
}

function column(text, offset) {
  return offset - (text.lastIndexOf("\n", offset - 1) + 1);
}

function render(value, indent) {
  const block = yaml.stringify(value, { indent: 2, lineWidth: 0 });
  const prefix = " ".repeat(indent);
  return block.replace(/^(?=.)/gm, prefix);
}

function insertLines(text, at, block) {
  const head = text.slice(0, at);
  return head + (head && !head.endsWith("\n") ? "\n" : "") + block + text.slice(at);
}

function appendRow(text, root, row) {
  const block = render([row], 0);
  if (yaml.isSeq(root) && root.items.length) {
    if (root.flow) throw new PatchError(INLINE);
    return insertLines(text, lineEnd(text, root), render([row], column(text, dashOf(root, 0))));
  }
  if (yaml.isSeq(root) || yaml.isScalar(root)) {
    // An empty list (`[]`) or null: put the first row in its place.
    const end = lineEnd(text, root);
    const comment = text.slice(root.range[1], end).trim();
    return text.slice(0, root.range[0]) + block + (comment && `${comment}\n`) + text.slice(end);
  }
  return insertLines(text, text.length, block);
}

function insertPair(text, map, key, value) {
  if (map.flow) throw new PatchError(INLINE);
  const indent = column(text, map.items[0].key.range[0]);
  return insertLines(text, lineEnd(text, map), render({ [key]: value }, indent));
}

function replacePair(text, map, pair, value) {
  if (map.flow) throw new PatchError(INLINE);
  if (yaml.isScalar(pair.value) && !String(pair.value.type ?? "").startsWith("BLOCK") && typeof value !== "object") {
    const [from, to] = pair.value.range;
    const scalar = yaml.stringify(value, { lineWidth: 0 }).trimEnd();
    // Only the value itself, so that a comment on its line stays.
    if (to > from && !scalar.includes("\n")) return text.slice(0, from) + scalar + text.slice(to);
  }
  const start = pair.key.range[0];
  const end = lineEnd(text, pair.value, pair.key.range[1]);
  const block = render({ [keyOf(pair)]: value }, column(text, start)).trimStart();
  return text.slice(0, start) + block + text.slice(end);
}

function deletePair(text, map, pair) {
  const start = pair.key.range[0];
  const lineStart = text.lastIndexOf("\n", start - 1) + 1;
  const end = lineEnd(text, pair.value, pair.key.range[1]);
  if (map.items.length > 1 && !text.slice(lineStart, start).trim()) return text.slice(0, lineStart) + text.slice(end);
  // The pair shares its line with a list dash: pull the next one up.
  const next = map.items[map.items.indexOf(pair) + 1];
  if (!next) throw new PatchError("无法定位配置项");
  return text.slice(0, start) + text.slice(next.key.range[0]);
}

function findLast(items, test) {
  for (let index = items.length - 1; index >= 0; index -= 1) if (test(items[index])) return items[index];
  return undefined;
}
