import fs from "node:fs";
import path from "node:path";
import type { Plugin } from "vite";

/**
 * Vite leaves the code of workers out of its manifest. But the manifest decides which files
 * precompress-assets.mjs compresses and which ones the host lets a browser keep.
 */
export function workerManifestPlugin(): Plugin {
  return {
    name: "worker-manifest",
    apply: "build",
    writeBundle({ dir }, bundle) {
      const target = path.join(dir ?? "dist", ".vite/manifest.json");
      const manifest = JSON.parse(fs.readFileSync(target, "utf8")) as Record<string, { file: string; css?: string[]; assets?: string[] }>;
      const listed = new Set(Object.values(manifest).flatMap(({ file, css = [], assets = [] }) => [file, ...css, ...assets]));
      for (const { type, fileName } of Object.values(bundle)) {
        if (type === "asset" && /-[\w-]{8}\.m?js$/.test(fileName) && !listed.has(fileName)) manifest[fileName] = { file: fileName };
      }
      fs.writeFileSync(target, JSON.stringify(manifest, null, 2));
    },
  };
}
