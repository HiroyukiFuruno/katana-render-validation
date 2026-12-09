import fs from "node:fs";
import { isDeepStrictEqual } from "node:util";
import { z } from "zod";
import { canonicalRegularFile, type FileRecord, verifyFileRecord } from "./file-records";
import { type CargoArtifactSchema, validateManagedCliArtifact } from "./managed-cargo-artifact";
import { cargoMetadataSchema } from "./managed-input-schemas";
import { parseManagedJson } from "./managed-json";
import { requireBound, same } from "./owned-process";

export interface ManagedCargoOwnerProfile {
  cwd: string;
  targetDirectory: string;
  packageId: string;
  packageName: string;
  packageManifestPath: string;
  targetName: string;
  targetSrcPath: string;
  binaryPath: string;
}

export function readManagedCargoRaw(pin: FileRecord): string {
  const raw = fs.readFileSync(canonicalRegularFile(pin.path, "Cargo raw"), "utf8");
  verifyFileRecord(pin, "Cargo raw");
  return raw;
}

export function verifyManagedCargoMetadata(value: unknown, owner: ManagedCargoOwnerProfile): void {
  const data = cargoMetadataSchema.parse(value);
  requireBound(
    data.workspace_root === owner.cwd && data.target_directory === owner.targetDirectory,
    "metadata root differs",
  );
  const packages = data.packages.filter(
    (item) =>
      item.id === owner.packageId ||
      item.name === owner.packageName ||
      item.manifest_path === owner.packageManifestPath,
  );
  requireBound(
    new Set(data.packages.map((item) => item.id)).size === data.packages.length &&
      packages.length === 1,
    "metadata package is not unique",
  );
  const pkg = packages[0];
  requireBound(
    pkg !== undefined &&
      pkg.id === owner.packageId &&
      pkg.name === owner.packageName &&
      pkg.manifest_path === owner.packageManifestPath,
    "package identity differs",
  );
  same(pkg?.features, {}, "CLI metadata feature inventory");
  const manifest = z
    .object({ features: z.record(z.string(), z.array(z.string())).optional() })
    .passthrough()
    .parse(Bun.TOML.parse(fs.readFileSync(owner.packageManifestPath, "utf8")));
  same(manifest.features ?? {}, {}, "CLI source feature inventory");
  const target = pkg?.targets.filter((item) => item.name === owner.targetName);
  requireBound(
    target?.length === 1 &&
      isDeepStrictEqual(target[0]?.kind, ["bin"]) &&
      target[0]?.src_path === owner.targetSrcPath,
    "metadata target differs",
  );
}

export function parseManagedCargoEvents(raw: string) {
  return raw
    .split(/\r?\n/)
    .filter((line) => line.trim())
    .map((line) =>
      z.object({ reason: z.string() }).passthrough().parse(parseManagedJson(line, "Cargo JSON")),
    );
}

export function verifyManagedCargoTerminalOutput(
  raw: string,
  artifactValue: unknown,
  buildFinishedValue: unknown,
  owner: ManagedCargoOwnerProfile,
  cargoArtifactSchema: CargoArtifactSchema,
) {
  const events = parseManagedCargoEvents(raw);
  const artifacts = events.filter(
    (event) =>
      event.reason === "compiler-artifact" &&
      event.package_id === owner.packageId &&
      z.object({ name: z.string() }).passthrough().parse(event.target).name === owner.targetName,
  );
  requireBound(
    artifacts.length === 1 &&
      events.filter((event) => event.reason === "build-finished").length === 1 &&
      events.at(-1)?.reason === "build-finished" &&
      events.at(-1)?.success === true,
    "Cargo artifact/finish is not unique terminal success",
  );
  same(artifacts[0], artifactValue, "raw Cargo artifact");
  same(events.at(-1), buildFinishedValue, "raw Cargo finish");
  const artifact = validateManagedCliArtifact(artifactValue, cargoArtifactSchema);
  requireBound(
    artifact.executable === owner.binaryPath &&
      artifact.filenames.includes(owner.binaryPath) &&
      artifact.target.src_path === owner.targetSrcPath,
    "Cargo binary/target differs",
  );
  return artifact;
}
