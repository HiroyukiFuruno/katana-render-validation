import fs from "node:fs";
import path from "node:path";
import type { RustFactsHostInputs } from "./rust-facts-host-inputs";
import { hostFileRecord } from "./rust-facts-host-inputs";

export function hostFixtureInputs(root: string, environment: NodeJS.ProcessEnv = process.env) {
  const metadata = {
    target_directory: path.join(root, "target"),
    packages: [
      {
        id: "host",
        name: "kdr-linter",
        manifest_path: path.join(root, "crates/kdr-linter/Cargo.toml"),
      },
      {
        id: "dependency",
        name: "host-dependency",
        manifest_path: path.join(root, "dependency/Cargo.toml"),
      },
    ],
    resolve: {
      nodes: [
        { id: "host", dependencies: ["dependency"] },
        { id: "dependency", dependencies: [] },
      ],
    },
  };
  const names = ["just", "cargo", "rustc", "rtk", "python3", "bun"] as const;
  const tools = Object.fromEntries(
    names.map((name) => {
      const executable = name === "rtk" ? (environment.RTK ?? name) : name;
      const located =
        name === "bun" && environment === process.env
          ? process.execPath
          : executable && Bun.which(executable, { cwd: root, PATH: environment.PATH ?? "" });
      if (!located) {
        if (name === "rtk" && !environment.RTK) return [name, null];
        throw new Error(`missing fixture tool ${name}`);
      }
      const record = hostFileRecord(fs.realpathSync(located));
      return [name, { launcher: record, executable: record }];
    }),
  ) as RustFactsHostInputs["tools"];
  return { metadata, tools };
}

const authorityFiles = [
  "Cargo.toml",
  "Cargo.lock",
  "Justfile",
  "moon.yml",
  "package.json",
  "bun.lock",
  "scripts/runtime-bundles/runtime-rust-facts-host.ts",
  "scripts/runtime-bundles/runtime-rust-facts-host-inputs.ts",
  "scripts/runtime-bundles/runtime-rust-facts-host-protocol.ts",
  "scripts/runtime-bundles/runtime-unused-mathjax.ts",
  "scripts/runtime-bundles/runtime-unused-native-width-hash.ts",
  "scripts/runtime-bundles/runtime-unused-rust-classic.ts",
  "scripts/html/harness-contract-graph.ts",
  "scripts/html/harness-contract-policy.json",
  "scripts/quality/owned-validation-contract.ts",
] as const;

export const authorities = [
  ...authorityFiles,
  "scripts/build/cargo_capacity_guard.py",
  "scripts/release/toml_loader.py",
  "crates/kdr-linter/Cargo.toml",
  "crates/kdr-linter/src/bin/mathjax_consumer_facts.rs",
  "dependency/Cargo.toml",
  "dependency/src/lib.rs",
];

export const fixtureProfile = {
  packageName: "kdr-linter",
  manifestPath: "crates/kdr-linter/Cargo.toml",
  authorityFiles,
  pythonSourceDirectories: ["scripts/build", "scripts/release"],
} as const;
