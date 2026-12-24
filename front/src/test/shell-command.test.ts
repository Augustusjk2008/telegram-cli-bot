import { expect, test } from "vitest";
import { readCommandFiles, readCommandLine } from "../utils/shellCommand";

const lines = (from: number, to = Infinity) => ({ from, to });

test.each([
  ["cd app && grep -rn useStore src/main.ts | head", "read", "src/main.ts"],
  ["sed -n 1,80p src/a.ts", "read", "src/a.ts"],
  ["sed -i 's/a/b/' src/a.ts", "edit", "src/a.ts"],
  ["cat > notes/todo.md <<'EOF'\nnpm test; cat x.md\nEOF", "edit", "notes/todo.md"],
  ["git diff --stat", "read", "git"],
  ["git commit -m 'rm old.ts'", "run", "git"],
  ["npx vitest run src/a.test.ts 2>&1 | tail -20", "run", "vitest"],
  ["CI=1 timeout 60 python3 scripts/build.py > /dev/null", "run", "scripts/build.py"],
  ["env -u HTTP_PROXY -u HTTPS_PROXY git status --short", "read", "git"],
  ["sudo -u web systemctl restart orbit", "run", "systemctl"],
  ["ls -la dist; rm dist/old.js", "edit", "dist/old.js"],
  ["echo done", "run", "shell"],
  ["for i in 1 2 3; do [ -s out.txt ] && break; sleep 2; done; ! grep -q Error out.txt", "read", "out.txt"],
])("tells what a command does: %s", (script, kind, target) => {
  expect(readCommandLine(script)).toMatchObject({ kind, target });
});

test.each([
  ["cd /repo/front && sed -n '120,180p' src/a.ts", "/repo/front", "src/a.ts", lines(120, 180)],
  ["sed -n '10,20p;300p' src/a.ts", "", "src/a.ts", lines(10, 20)],
  ["cat README.md", "", "README.md", lines(1)],
  ["cat -n src/a.ts | head -40", "", "src/a.ts", lines(1, 40)],
  ["nl -ba src/a.ts | sed -n '50,60p'", "", "src/a.ts", lines(50, 60)],
  ["tail -n +200 src/a.ts |\n  head -n 25", "", "src/a.ts", lines(200, 224)],
  ["tail -30 build.log", "", "build.log", lines(-30)],
  ["awk 'NR>=5 && NR<9' src/a.ts", "", "src/a.ts", lines(5, 8)],
  ["head Makefile", "", "Makefile", lines(1, 10)],
  ["S=/tmp/work; sed -n 3p \"$S/a.txt\"", "", "/tmp/work/a.txt", lines(3, 3)],
  ["Get-Content src\\main.ts | Select-Object -Skip 100 -First 50", "", "src\\main.ts", lines(101, 150)],
])("finds the lines a command shows: %s", (script, folder, path, range) => {
  expect(readCommandFiles(script).files[0]).toEqual({ kind: "read", path, folder, lines: range });
});

test("a search is a look at a file only when it searches one", () => {
  expect(readCommandFiles("grep -n 'a.b' src/a.ts | head -5").files).toEqual([{ kind: "read", path: "src/a.ts", folder: "" }]);
  expect(readCommandFiles("grep -rn useStore src; rg -n foo src/a.ts src/b.ts; grep -c x a.ts; ls src; wc -l src/a.ts").files).toEqual([]);
});

test("follows the folder through a script and tells where it ends", () => {
  const { files, folder } = readCommandFiles("cd front && cat a.ts; cd src/app\nsed -n 5p b.ts");
  expect(files.map((file) => [file.folder, file.path])).toEqual([["front", "a.ts"], ["front/src/app", "b.ts"]]);
  expect(folder).toBe("front/src/app");
});

test.each([
  ["cat > notes/todo.md <<'EOF'\n- one\nEOF", ["notes/todo.md"]],
  ["sed -i 's/a/b/' src/a.ts src/b.ts", ["src/a.ts", "src/b.ts"]],
  ["d=src && f=${d}/a.ts && sed -i 's/$/;/' $f && f=$(ls) && sed -i 's/a/b/' $f", ["src/a.ts"]],
  ["python3 - <<'PY'\nfrom pathlib import Path\np = Path('src/a.ts')\ns = p.read_text()\np.write_text(s.replace('x', 'y'))\nPY", ["src/a.ts"]],
  ["python3 -c \"open('out/a.json', 'w').write('1')\"", ["out/a.json"]],
  ["python3 - <<'PY'\nroot = Path('/repo')\ntarget = root / 'docs' / 'a.md'\nwith open(target, 'w', encoding='utf-8') as f:\n    f.write('hello')\nPY", ["/repo/docs/a.md"]],
  ["python3 - <<'PY'\ndef edit(path, old, new):\n    p = Path(path)\n    p.write_text(p.read_text().replace(old, new))\nedit('src/a.ts', '''import x from \"./b.ts\"\n''', '''c\n''')\nPY", ["src/a.ts"]],
  ["node -e \"require('fs').writeFileSync('a.json', '{}')\"", ["a.json"]],
  ["python3 - <<'PY'\nprint(open('src/a.ts', 'r').read())\nPY", []],
  ["npm test | tee /tmp/test.log > /dev/null", []],
])("finds the files a command writes: %s", (script, paths) => {
  expect(readCommandFiles(script).files.map(({ kind, path }) => [kind, path])).toEqual(paths.map((path) => ["edit", path]));
});
