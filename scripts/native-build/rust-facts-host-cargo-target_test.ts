import { expect, test } from "bun:test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { matchesRustFactsCargoTarget } from "./rust-facts-host-inputs";

test("the real Just and Cargo metadata accept only the owner's exact target", () => {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "facts-cargo-target-")));
  try {
    fs.mkdirSync(path.join(root, "src"));
    fs.writeFileSync(path.join(root, "src", "lib.rs"), "");
    fs.writeFileSync(path.join(root, "Cargo.toml"), [
      "[package]", 'name = "facts-cargo-target-fixture"', 'version = "0.1.0"', 'edition = "2024"',
      "[workspace]", "",
    ].join("\n"));
    fs.writeFileSync(path.join(root, "Justfile"), [
      "root := justfile_directory()",
      "rust-facts-host-metadata:",
      '    @CARGO_TARGET_DIR={{quote(root + "/target")}} cargo metadata --locked --format-version 1',
      "",
    ].join("\n"));
    execFileSync("cargo", ["generate-lockfile", "--offline"], { cwd: root });
    const output = execFileSync("just", ["rust-facts-host-metadata"], { cwd: root, encoding: "utf8" });
    const value: unknown = JSON.parse(output);
    if (typeof value !== "object" || value === null || !("target_directory" in value) ||
        typeof value.target_directory !== "string") throw new Error("Cargo target metadata is missing");
    expect(matchesRustFactsCargoTarget(root, value.target_directory)).toBe(true);
    expect(matchesRustFactsCargoTarget(root, `${root}/target`)).toBe(true);
    expect(matchesRustFactsCargoTarget(root, `${root}/other/../target`)).toBe(false);
    expect(matchesRustFactsCargoTarget(root, `${root}//target`)).toBe(false);
    expect(matchesRustFactsCargoTarget(root, `${root}/different-target`)).toBe(false);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});
