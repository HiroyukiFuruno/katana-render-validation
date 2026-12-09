import { afterAll, expect, test } from "bun:test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  currentRustFactsHostInputs,
  parseRustFactsHostMetadata,
  type RustFactsHostOwnerProfile,
} from "./rust-facts-host-inputs";
import { hostFileRecord } from "./rust-facts-host-protocol";

const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "rust-facts-host-inputs-")));
const source = (relative: string, content = `fixture:${relative}\n`) => {
  const file = path.join(root, relative);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, content);
  return file;
};
const tools = ["just", "cargo", "rustc", "python3", "bun"].map((name) => source(`tools/${name}`, `tool:${name}\n`));
for (const file of tools) fs.chmodSync(file, 0o755);
fs.writeFileSync(tools[0]!, `#!/bin/sh\nprintf '%s\\n' "$0"\n`);
const metadata = parseRustFactsHostMetadata(
  Buffer.from(
    JSON.stringify({
      packages: [
        { id: "owner 0.1.0", name: "owner", manifest_path: path.join(root, "crates/owner/Cargo.toml") },
        { id: "dependency 0.1.0", name: "dependency", manifest_path: path.join(root, "dependency/Cargo.toml") },
      ],
      resolve: {
        nodes: [
          { id: "owner 0.1.0", dependencies: ["dependency 0.1.0"] },
          { id: "dependency 0.1.0", dependencies: [] },
        ],
      },
      target_directory: path.join(root, "target"),
    }),
  ),
);
const profile: RustFactsHostOwnerProfile = {
  packageName: "owner",
  manifestPath: "crates/owner/Cargo.toml",
  authorityFiles: ["Cargo.toml", "Cargo.lock", "Justfile", "owner-authority.ts"],
  pythonSourceDirectories: ["scripts/build"],
};
for (const file of [
  "Cargo.toml",
  "Cargo.lock",
  "Justfile",
  "owner-authority.ts",
  "crates/owner/Cargo.toml",
  "crates/owner/src/lib.rs",
  "dependency/Cargo.toml",
  "dependency/src/lib.rs",
  "scripts/build/check.py",
])
  source(file);
fs.writeFileSync(
  path.join(root, "Justfile"),
  "NATIVE_JUST_EXECUTABLE := just_executable()\n",
);

const preparedTools = {
  just: { launcher: hostFileRecord(tools[0]!), executable: hostFileRecord(tools[0]!), invocationPath: tools[0] },
  cargo: { launcher: hostFileRecord(tools[1]!), executable: hostFileRecord(tools[1]!) },
  rustc: { launcher: hostFileRecord(tools[2]!), executable: hostFileRecord(tools[2]!) },
  python3: { launcher: hostFileRecord(tools[3]!), executable: hostFileRecord(tools[3]!) },
  bun: { launcher: hostFileRecord(tools[4]!), executable: hostFileRecord(tools[4]!) },
  rtk: null,
};
const environment = { ...process.env, PATH: `${path.join(root, "tools")}${path.delimiter}${process.env.PATH ?? ""}`, RTK: "" };

afterAll(() => fs.rmSync(root, { recursive: true, force: true }));

test("owner profile includes dependency closure and explicit authority inputs", () => {
  const inputs = currentRustFactsHostInputs(root, metadata, profile, preparedTools, environment);
  const paths = inputs.files.map((file) => file.path);
  expect(paths).toContain(path.join(root, "dependency/src/lib.rs"));
  expect(paths).toContain(path.join(root, "scripts/build/check.py"));
  expect(paths).toContain(path.join(root, "owner-authority.ts"));
  expect(inputs.tools.rtk).toBeNull();
});

test("source closure rejects symlinks instead of widening the input set", () => {
  const link = path.join(root, "dependency/src/link.rs");
  fs.symlinkSync(path.join(root, "dependency/src/lib.rs"), link);
  try {
    expect(() => currentRustFactsHostInputs(root, metadata, profile, preparedTools, environment)).toThrow(
      "host source closure contains a symlink",
    );
  } finally {
    fs.unlinkSync(link);
  }
});

test("incomplete owner profile is rejected without fallback inputs", () => {
  expect(() =>
    currentRustFactsHostInputs(
      root,
      metadata,
      { ...profile, authorityFiles: [] },
      preparedTools,
      environment,
    ),
  ).toThrow("owner profile is incomplete");
});
