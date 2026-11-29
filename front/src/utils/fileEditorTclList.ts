// Tcl decodes backslashes in quoted list elements before switch evaluates an arm.
const listCharacters = /\\(?:x([\da-fA-F]{1,2})|u([\da-fA-F]{1,4})|U([\da-fA-F]{1,8})|([0-3][0-7]{0,2}|[4-7][0-7]?)|([\s\S])|$)|[^\\]/g;
const controls: Record<string, string> = {
  a: "\x07", b: "\b", f: "\f", n: "\n", r: "\r", t: "\t", v: "\v",
};

export function decodeTclListSegment(source: string, from: number) {
  const characters: string[] = [];
  const offsets = [from];
  let joinsNextLine = false;
  for (const match of source.slice(from).matchAll(listCharacters)) {
    const [raw, hexByte, hexShort, hexLong, octal, escaped] = match;
    const hex = hexByte ?? hexShort ?? hexLong;
    let value = raw;
    if (hex || octal) {
      const point = Number.parseInt(hex ?? octal, hex ? 16 : 8);
      value = String.fromCodePoint(point <= 0x10ffff ? point : 0xfffd);
    } else if (escaped !== undefined) {
      value = controls[escaped] ?? escaped;
    } else if (raw === "\\") {
      value = " ";
      joinsNextLine = true;
    }
    characters.push(value);
    const end = from + match.index + raw.length;
    for (let i = 0; i < value.length; i++) offsets.push(end);
  }
  return { text: characters.join(""), offsets, joinsNextLine };
}
