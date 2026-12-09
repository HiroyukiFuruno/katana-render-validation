import { describe, expect, test } from "bun:test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { sha256 } from "./file-records";
import { createManagedBuildInputSchemas } from "./managed-input-schemas";
import {
  parseManagedCargoEvents,
  readManagedCargoRaw,
  verifyManagedCargoMetadata,
  verifyManagedCargoTerminalOutput,
  type ManagedCargoOwnerProfile,
} from "./managed-cargo-output";

const { cargoArtifactSchema } = createManagedBuildInputSchemas({
  packageName: "katana-render-runtime-cli",
  targetName: "krr",
  capacityPolicy: { metric: "unique-inode-allocated-bytes", metric_version: 1, baseline_bytes: 1, factor: 2 },
});
const owner: ManagedCargoOwnerProfile = {
  cwd: "/unit",
  targetDirectory: "/unit/target",
  packageId: "unit#cli",
  packageName: "katana-render-runtime-cli",
  packageManifestPath: "/unit/crates/katana-render-runtime-cli/Cargo.toml",
  targetName: "krr",
  targetSrcPath: "/unit/crates/katana-render-runtime-cli/src/main.rs",
  binaryPath: "/unit/target/debug/krr",
};
const metadata = {
  version: 1,
  workspace_root: "/unit",
  target_directory: "/unit/target",
  packages: [{ id: "unit#cli", name: owner.packageName, manifest_path: owner.packageManifestPath,
    features: {}, targets: [{ name: "krr", kind: ["bin"], src_path: owner.targetSrcPath }] }],
};
const artifact = {
  reason: "compiler-artifact", package_id: owner.packageId,
  executable: owner.binaryPath, fresh: true, filenames: [owner.binaryPath], features: [],
  profile: { opt_level: "0", debuginfo: 2, debug_assertions: true, overflow_checks: true, test: false },
  target: { name: "krr", kind: ["bin"], src_path: owner.targetSrcPath },
};
const finished = { reason: "build-finished", success: true };

describe("managed Cargo output boundary", () => {
  test("metadata root/package/target and feature inventories stay strict", () => {
    const directory = fs.mkdtempSync(path.join(os.tmpdir(), "managed-cargo-metadata-"));
    try {
      const packageManifestPath = path.join(directory, "Cargo.toml");
      const localOwner = { ...owner, packageManifestPath };
      const matching = {
        ...metadata,
        packages: [{ ...metadata.packages[0], manifest_path: packageManifestPath }],
      };
      fs.writeFileSync(packageManifestPath, "[package]\nname = \"katana-render-runtime-cli\"\n");
      expect(() => verifyManagedCargoMetadata(matching, localOwner)).not.toThrow();
      expect(() => verifyManagedCargoMetadata({ ...matching, workspace_root: "/other" }, localOwner)).toThrow();
      const malformedUnrelatedPackage = { ...matching, packages: [...matching.packages, { id: "other" }] };
      expect(() => verifyManagedCargoMetadata(malformedUnrelatedPackage, localOwner)).toThrow();
      fs.appendFileSync(packageManifestPath, "[features]\nextra = []\n");
      expect(() => verifyManagedCargoMetadata(matching, localOwner)).toThrow(/source feature inventory/);
    } finally {
      fs.rmSync(directory, { recursive: true, force: true });
    }
  });

  test("terminal success requires one matching artifact and final build-finished", () => {
    const raw = JSON.stringify(artifact) + "\n" + JSON.stringify(finished) + "\n";
    expect(verifyManagedCargoTerminalOutput(raw, artifact, finished, owner, cargoArtifactSchema).executable)
      .toBe(owner.binaryPath);
    expect(() => verifyManagedCargoTerminalOutput(
      JSON.stringify({ ...artifact, executable: "/other" }) + "\n" + JSON.stringify(finished),
      artifact, finished, owner, cargoArtifactSchema,
    )).toThrow();
    expect(() => verifyManagedCargoTerminalOutput(raw + JSON.stringify(finished), artifact, finished, owner, cargoArtifactSchema)).toThrow();
  });

  test("Cargo raw duplicate decoded keys are rejected before event validation", () => {
    expect(() => parseManagedCargoEvents('{"reason":"compiler-artifact","reason":"build-finished"}')).toThrow(/Duplicate managed JSON key/);
  });

  test("raw Cargo input is bound to its actual file record before parsing", () => {
    const directory = fs.mkdtempSync(path.join(process.cwd(), ".managed-cargo-output-"));
    try {
      const rawPath = path.join(directory, "cargo.stdout.raw");
      fs.writeFileSync(rawPath, '{"reason":"build-finished","success":true}\n');
      const bytes = fs.readFileSync(rawPath);
      expect(readManagedCargoRaw({ path: rawPath, sha256: sha256(bytes), size: bytes.length })).toContain("build-finished");
      expect(() => readManagedCargoRaw({ path: rawPath, sha256: "0".repeat(64), size: bytes.length })).toThrow();
    } finally {
      fs.rmSync(directory, { recursive: true, force: true });
    }
  });
});
