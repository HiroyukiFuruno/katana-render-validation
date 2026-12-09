import path from "node:path";
import { z } from "zod";
import {
  digest,
  environment,
  managedFileSchema,
  natural,
  ns,
  positive,
  strings,
} from "./managed-schema-fields";

export const rustToolLauncherSchema = z
  .object({ path: z.string(), resolvedPath: z.string(), sha256: digest, resolutionArgv: strings })
  .strict()
  .superRefine((launcher, context) => {
    if (launcher.resolutionArgv.length === 0) return;
    const name = launcher.path.slice(launcher.path.lastIndexOf("/") + 1);
    if (
      (name !== "cargo" && name !== "rustc") ||
      launcher.resolutionArgv.length !== 3 ||
      launcher.resolutionArgv[0] !== launcher.resolvedPath ||
      launcher.resolutionArgv[1] !== "which" ||
      launcher.resolutionArgv[2] !== name
    ) {
      context.addIssue({
        code: "custom",
        message: "Rustup resolution argv differs",
        path: ["resolutionArgv"],
      });
    }
  });
const normalizedAbsolutePath = z
  .string()
  .refine(
    (value) => path.isAbsolute(value) && path.normalize(value) === value,
    "path must be normalized and absolute",
  );
export const justToolLauncherSchema = z
  .object({
    path: normalizedAbsolutePath,
    resolvedPath: normalizedAbsolutePath,
    sha256: digest,
    resolutionArgv: strings,
  })
  .strict()
  .superRefine((launcher, context) => {
    if (
      path.basename(launcher.path) !== "just" ||
      launcher.resolutionArgv.length !== 3 ||
      launcher.resolutionArgv[0] !== launcher.path ||
      launcher.resolutionArgv[1] !== "--evaluate" ||
      launcher.resolutionArgv[2] !== "NATIVE_JUST_EXECUTABLE"
    ) {
      context.addIssue({
        code: "custom",
        message: "Just launcher identity or resolution argv differs",
        path: ["resolutionArgv"],
      });
    }
  });

export const files = z.array(managedFileSchema);
export const managedIdentitySchema = managedFileSchema
  .extend({
    device: natural,
    inode: positive,
    mtimeNs: ns,
    ctimeNs: ns,
  })
  .strict();
const protectedIdentity = managedFileSchema
  .extend({ dev: natural, ino: positive, mode: natural })
  .strict();

export const managedSourceSchema = z
  .object({
    schema: z.literal("krr-native-build-source-manifest-v1"),
    digest,
    files,
  })
  .strict();

// Cargoの追加API項目は保持し、KRRが使う意味と型を狭める。
export const cargoMetadataSchema = z
  .object({
    version: z.literal(1),
    workspace_root: z.string(),
    target_directory: z.string(),
    packages: z.array(
      z
        .object({
          id: z.string(),
          name: z.string(),
          manifest_path: z.string(),
          features: z.record(z.string(), z.array(z.string())),
          targets: z.array(
            z
              .object({ name: z.string(), kind: z.array(z.string()), src_path: z.string() })
              .passthrough(),
          ),
        })
        .passthrough(),
    ),
  })
  .passthrough();

export interface ManagedBuildInputProfile {
  packageName: string;
  targetName: string;
  capacityPolicy: {
    metric: string;
    metric_version: number;
    baseline_bytes: number;
    factor: number;
  };
}

export function createManagedBuildInputSchemas(profile: ManagedBuildInputProfile) {
  const capacityPolicyFields = profile.capacityPolicy;
  const capacityThresholdBytes = capacityPolicyFields.baseline_bytes * capacityPolicyFields.factor;

  const packageSchema = z
    .object({
      id: z.string().min(1),
      name: z.literal(profile.packageName),
      manifestPath: z.string(),
    })
    .strict();
  const targetSchema = z
    .object({ name: z.literal(profile.targetName), kind: z.tuple([z.literal("bin")]), srcPath: z.string() })
    .strict();

  const policy = z
    .object({
      metric: z.literal(capacityPolicyFields.metric),
      metric_version: z.literal(capacityPolicyFields.metric_version),
      baseline_bytes: z.literal(capacityPolicyFields.baseline_bytes),
      factor: z.literal(capacityPolicyFields.factor),
      threshold_bytes: z.literal(capacityThresholdBytes),
      target: z.string(),
    })
    .strict();
  const managedCapacitySchema = z
    .object({
      state: managedFileSchema,
      protectedRegistry: managedFileSchema,
      refs: z.array(protectedIdentity).min(1),
      capacityPolicy: policy,
      environmentValue: z.string(),
      environmentSha256: digest,
    })
    .strict();
  const managedSnapshotSchema = z
    .object({
      source: files,
      tools: z
        .object({
          cargo: managedFileSchema,
          rustc: managedFileSchema,
          rtk: managedFileSchema,
          just: managedFileSchema,
          python3: managedFileSchema,
          git: managedFileSchema,
          bash: managedFileSchema,
          bun: managedFileSchema,
          lsof: managedFileSchema,
        })
        .strict(),
      toolLaunchers: z
        .object({
          cargo: rustToolLauncherSchema,
          rustc: rustToolLauncherSchema,
          just: justToolLauncherSchema.optional(),
        })
        .strict(),
      control: files,
      environment,
      environmentSha256: digest,
      capacityAdmission: managedCapacitySchema,
      toolchainFiles: files,
      toolchainAbsent: strings,
    })
    .strict();

  const cargoArtifactSchema = z
    .object({
      executable: z.string(),
      fresh: z.boolean(),
      filenames: z.array(z.string()),
      features: z.array(z.string()),
      profile: z
        .object({
          opt_level: z.enum(["0", "1", "2", "3", "s", "z"]),
          debuginfo: z.union([
            z.null(),
            z.enum(["line-directives-only", "line-tables-only"]),
            natural.max(2),
          ]),
          debug_assertions: z.boolean(),
          overflow_checks: z.boolean(),
          test: z.literal(false),
        })
        .strict(),
      target: z
        .object({ name: z.literal(profile.targetName), kind: z.tuple([z.literal("bin")]), src_path: z.string() })
        .passthrough(),
    })
    .passthrough();
  return {
    packageSchema,
    targetSchema,
    managedCapacitySchema,
    managedSnapshotSchema,
    cargoArtifactSchema,
  };
}
