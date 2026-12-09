import { expect, test } from "bun:test";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const originalRoot = process.env.KRR_BROWSER_BASELINE;
if (!originalRoot) throw new Error("KRR_BROWSER_BASELINE must point to the pinned original source");

const original = path.join(originalRoot, "scripts", "mermaid", "rasterize-svg-dir.ts");
const migrated = fileURLToPath(new URL("./rasterize-svg-dir.ts", import.meta.url));

function rasterize(program: string, input: string, output: string) {
  return spawnSync(process.execPath, [
    "run", program, "--input", input, "--output", output, "--theme", "dark",
  ], { encoding: "utf8" });
}

test("preserves browser PNGs, input filtering, and capture sizing", () => {
  const work = fs.mkdtempSync(path.join(os.tmpdir(), "krr-browser-raster-parity-"));
  try {
    const input = path.join(work, "input");
    const expected = path.join(work, "expected");
    const actual = path.join(work, "actual");
    fs.mkdirSync(input);
    fs.writeFileSync(path.join(input, "width-height.svg"),
      '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="160" viewBox="0 0 80 160"><path d="M1 1h78v158H1z" fill="red"/></svg>');
    fs.writeFileSync(path.join(input, "viewbox.svg"),
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 40"><text x="5" y="15">KRR</text></svg>');
    fs.writeFileSync(path.join(input, "empty.svg"), "\n");
    const before = rasterize(original, input, expected);
    const after = rasterize(migrated, input, actual);
    expect(before.status, before.stderr).toBe(0);
    expect(after.status, after.stderr).toBe(0);
    expect(fs.readdirSync(actual).sort()).toEqual(["viewbox.png", "width-height.png"]);
    for (const file of fs.readdirSync(expected)) {
      expect(fs.readFileSync(path.join(actual, file))).toEqual(fs.readFileSync(path.join(expected, file)));
    }
    const again = rasterize(migrated, input, actual);
    expect(again.status).not.toBe(0);
    expect(again.stderr).toContain("EEXIST");
    expect(fs.readdirSync(actual).sort()).toEqual(["viewbox.png", "width-height.png"]);
  } finally {
    fs.rmSync(work, { recursive: true, force: true });
  }
});

test("retains the original rejection when an SVG omits its viewBox", () => {
  const work = fs.mkdtempSync(path.join(os.tmpdir(), "krr-browser-invalid-viewbox-"));
  try {
    const input = path.join(work, "input");
    fs.mkdirSync(input);
    fs.writeFileSync(path.join(input, "no-viewbox.svg"),
      '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="160"><path d="M1 1h78v158H1z" fill="red"/></svg>');
    const before = rasterize(original, input, path.join(work, "original"));
    const after = rasterize(migrated, input, path.join(work, "candidate"));
    expect(before.status).not.toBe(0);
    expect(after.status).toBe(before.status);
    expect(before.stderr).toContain("SVG viewBox is invalid");
    expect(after.stderr).toContain("SVG viewBox is invalid");
  } finally {
    fs.rmSync(work, { recursive: true, force: true });
  }
});
