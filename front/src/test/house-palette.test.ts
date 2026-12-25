import { expect, test } from "vitest";
import { APART, OPPOSED, barOf, distance, paletteOf } from "../house/stage/palette";
import { builtinLibrary, resolveAppearance } from "../theme/resolveAppearance";

test("tells the states apart in every theme, also where the accent looks like a warning or a success", () => {
  const near = builtinLibrary().themes.flatMap((theme) => {
    const palette = paletteOf(resolveAppearance(theme));
    const { accent, red, green, warn, alarm } = palette;
    const { work, good, bad } = barOf(palette);
    const pairs: [string, string, string, number][] = [
      ["work and failure", accent, red, OPPOSED], ["work and new answer", accent, green, APART], ["work and waiting", accent, warn, APART],
      ["waiting and failure", warn, red, APART + 3], ["signal and failure", alarm, red, APART], ["cursor and failure", palette.cursor.slice(0, 7), red, APART],
      ["work and new answer in the bar", work, good, 20], ["work and failure in the bar", work, bad, 20],
    ];
    return pairs.filter(([, one, other, least]) => distance(one, other) < least - 0.5).map(([name, one, other]) => `${theme.name}: ${name} ${distance(one, other).toFixed(0)}`);
  });
  expect(near).toEqual([]);
});
