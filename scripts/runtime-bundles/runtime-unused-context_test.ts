import { expect, test } from "bun:test";
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  createUnusedBiomeConfiguration,
  runUnusedContextDiagnostics,
} from "./runtime-unused-context";

test("real Biome context keeps owner rules and binds the warning to the written source", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "runtime-unused-context-"));
  try {
    const dependencies = fileURLToPath(new URL("../../node_modules", import.meta.url));
    fs.symlinkSync(dependencies, path.join(root, "node_modules"), "dir");
    const policy = { files: { includes: ["src/**/*.ts"] }, linter: { enabled: true } };
    const configPath = path.join(root, "biome.json");
    fs.writeFileSync(configPath, JSON.stringify(policy));
    const directory = path.join(root, "context");
    fs.mkdirSync(directory);
    const config = createUnusedBiomeConfiguration(root, directory);
    const code = "/*😀*/ function candidate() { return 1; }";
    const result = runUnusedContextDiagnostics(root, directory, config, "producer", code);
    expect(JSON.parse(fs.readFileSync(configPath, "utf8"))).toEqual(policy);
    expect(JSON.parse(fs.readFileSync(config, "utf8"))).toEqual({
      ...policy,
      files: { includes: ["**/*.js"] },
    });
    expect(result.exit).toBe(1);
    expect(result.codeSha256).toBe(createHash("sha256").update(code).digest("hex"));
    expect(result.diagnostics).toHaveLength(1);
    expect(result.diagnostics[0]).toMatchObject({
      category: "lint/correctness/noUnusedVariables",
      severity: "warning",
      location: { start: { line: 1, column: 16 } },
    });
    const diagnostic = result.diagnostics[0];
    expect(diagnostic && path.resolve(root, diagnostic.location.path)).toBe(
      path.join(directory, "producer.js"),
    );
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});
