import { describe, expect, test } from "bun:test";
import { createManagedBuildSchemas } from "./managed-build-schemas";
import { managedFileSchema } from "./managed-schema-fields";

const pin = { path: "/unit/file", sha256: "a".repeat(64), size: 1 };
const capacity = {
  state: pin,
  protectedRegistry: pin,
  refs: [{ ...pin, dev: 1, ino: 2, mode: 33188 }],
  capacityPolicy: {
    metric: "unique-inode-allocated-bytes",
    metric_version: 1,
    baseline_bytes: 8053063680,
    factor: 2,
    threshold_bytes: 16106127360,
    target: "/unit/target",
  },
  environmentValue: '["/unit/file"]',
  environmentSha256: "b".repeat(64),
};
const rustToolLauncher = (name: string) => ({
  path: `/unit/${name}`,
  resolvedPath: "/unit/rustup",
  sha256: "c".repeat(64),
  resolutionArgv: ["/unit/rustup", "which", name],
});
const request = {
  schema: "krr-native-cli-guard-request-v2",
  attemptToken: "a".repeat(64),
  cwd: "/unit",
  target: "/unit/target",
  binaryPath: "/unit/target/debug/krr",
  issuedMonotonicNs: "1",
  expiresMonotonicNs: "120000000001",
  cargo: pin,
  rustc: pin,
  cargoLauncher: rustToolLauncher("cargo"),
  rustcLauncher: rustToolLauncher("rustc"),
  sourceManifest: pin,
  sourceDigest: "a".repeat(64),
  metadata: pin,
  metadataObservation: pin,
  expectedPackage: {
    id: "unit#cli",
    name: "katana-render-runtime-cli",
    manifestPath: "/unit/crates/katana-render-runtime-cli/Cargo.toml",
  },
  expectedTarget: {
    name: "krr",
    kind: ["bin"],
    srcPath: "/unit/crates/katana-render-runtime-cli/src/main.rs",
  },
  environment: { PATH: "/unit", RUSTFLAGS: "-D warnings" },
  environmentSha256: "a".repeat(64),
  guardCodePins: [pin],
  capacityAdmission: capacity,
};

const profile = {
  packageName: "katana-render-runtime-cli",
  targetName: "krr",
  capacityPolicy: capacity.capacityPolicy,
};
const { managedCapacitySchema, managedRequestSchema } = createManagedBuildSchemas(profile);

describe("managed CLI strict unit boundaries; no actual build evidence", () => {
  test("request keeps exact launcher and nested boundaries", () => {
    expect(Object.keys(managedRequestSchema.parse(request))).toHaveLength(21);
    for (const value of [
      { ...request, extra: true },
      { ...request, cargo: { ...pin, extra: true } },
      {
        ...request,
        cargoLauncher: { ...request.cargoLauncher, resolutionArgv: ["/other", "which", "cargo"] },
      },
      { ...request, expectedTarget: { ...request.expectedTarget, kind: ["lib"] } },
      { ...request, capacityAdmission: { ...capacity, extra: true } },
    ]) {
      expect(() => managedRequestSchema.parse(value)).toThrow();
    }
  });
  test("required request bindings cannot be omitted", () => {
    for (const key of [
      "sourceManifest",
      "rustc",
      "cargoLauncher",
      "rustcLauncher",
      "guardCodePins",
      "metadataObservation",
      "capacityAdmission",
    ] as const) {
      const value: { [key: string]: unknown } = { ...request };
      delete value[key];
      expect(() => managedRequestSchema.parse(value)).toThrow();
    }
  });
  test("fixed capacity and file shape reject threshold weakening and bool sizes", () => {
    expect(() =>
      managedCapacitySchema.parse({
        ...capacity,
        capacityPolicy: { ...capacity.capacityPolicy, threshold_bytes: 16106127361 },
      }),
    ).toThrow();
    expect(() => managedFileSchema.parse({ ...pin, size: true })).toThrow();
  });
});

test("a renderer profile pins its own package and target while keeping the original capacity contract", () => {
  const native = createManagedBuildSchemas({
    ...profile,
    packageName: "katana-render-mermaid",
    targetName: "mermaid",
  });
  const rendererRequest = {
    ...request,
    expectedPackage: {
      id: "unit#mermaid",
      name: "katana-render-mermaid",
      manifestPath: "/unit/Cargo.toml",
    },
    expectedTarget: { name: "mermaid", kind: ["bin"], srcPath: "/unit/src/bin/mermaid.rs" },
  };
  expect(native.managedRequestSchema.parse(rendererRequest)).toEqual(rendererRequest);
  expect(() => native.managedRequestSchema.parse(request)).toThrow();
  expect(() => managedRequestSchema.parse(rendererRequest)).toThrow();
});
