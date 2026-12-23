import { LanguageSupport, LRLanguage, type Language } from "@codemirror/language";
import { NodeProp, Tree, type PartialParse } from "@lezer/common";

/*
 * The editor parses a long file in stretches, each on top of the finished parts of the last one. When
 * a stretch ends inside a block, @lezer/lr 1.4.9 notes the indentation of the innermost open block on
 * everything around it as well. The next stretch then takes whole groups of functions for a part of
 * the body before them, and folding and the scope header get the file wrong.
 */

/** Matches no indentation: such a group is not used as a whole, but the statements in it still are. */
const NO_CONTEXT = Infinity;

function releaseGroups(node: Tree, context: number): Tree {
  const children = node.children.map((child) => (
    child instanceof Tree && child.prop(NodeProp.contextHash) === context ? releaseGroups(child, context) : child
  ));
  return new Tree(node.type, children, node.positions, node.length, node.type.isAnonymous
    ? [...node.propValues, [NodeProp.contextHash, NO_CONTEXT]] : node.propValues);
}

function releaseOpenBlocks(tree: Tree): Tree {
  for (const child of tree.children) {
    // Finished parts of the top level carry none.
    const context = child instanceof Tree ? child.prop(NodeProp.contextHash) : undefined;
    if (context) return releaseGroups(tree, context);
  }
  return tree;
}

class BlockParse implements PartialParse {
  constructor(private readonly parse: PartialParse) {}

  get parsedPos() {
    return this.parse.parsedPos;
  }

  get stoppedAt() {
    return this.parse.stoppedAt;
  }

  stopAt(position: number) {
    this.parse.stopAt(position);
  }

  advance() {
    const tree = this.parse.advance();
    return tree && releaseOpenBlocks(tree);
  }
}

const languages = new WeakMap<Language, Language>();

/** The same language with a parser that can stop inside an indented block and go on from there. */
export function withResumableBlocks({ language, support }: LanguageSupport): LanguageSupport {
  let resumable = languages.get(language);
  if (!resumable) {
    resumable = language instanceof LRLanguage ? language.configure({ wrap: (parse) => new BlockParse(parse) }) : language;
    languages.set(language, resumable);
  }
  return new LanguageSupport(resumable, support);
}
