import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { Resvg } from "@resvg/resvg-js";

const scriptDirectory = path.dirname(fileURLToPath(import.meta.url));
const repositoryRoot = path.resolve(scriptDirectory, "../../");
const svgPath = path.join(repositoryRoot, "lumen/static/lumen-mark.svg");
const outputDirectory = path.resolve(scriptDirectory, "../resources");
const outputPath = path.join(outputDirectory, "lumen-icon-512.png");

const svg = await readFile(svgPath, "utf8");
const renderer = new Resvg(svg, {
  fitTo: { mode: "width", value: 512 }
});
const rendered = renderer.render();

if (rendered.width !== 512 || rendered.height !== 512) {
  throw new Error(`Expected a 512×512 icon, got ${rendered.width}×${rendered.height}.`);
}

await mkdir(outputDirectory, { recursive: true });
await writeFile(outputPath, rendered.asPng());
console.log(`Rendered the shared Lumen mark to ${outputPath}`);
