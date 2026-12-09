import { describe, expect, test } from "bun:test";
import { createManagedBuildInputSchemas } from "./managed-input-schemas";
import { validateManagedCliArtifact } from "./managed-cargo-artifact";

const { cargoArtifactSchema } = createManagedBuildInputSchemas({
  packageName: "katana-render-runtime-cli",
  targetName: "krr",
  capacityPolicy: {
    metric: "unique-inode-allocated-bytes",
    metric_version: 1,
    baseline_bytes: 8053063680,
    factor: 2,
  },
});

const artifact = {
  executable: "/unit/target/debug/krr",
  fresh: true,
  filenames: ["/unit/target/debug/krr"],
  features: [],
  profile: {
    opt_level: "0",
    debuginfo: 2,
    debug_assertions: true,
    overflow_checks: true,
    test: false,
  },
  target: {
    name: "krr",
    kind: ["bin"],
    src_path: "/unit/crates/katana-render-runtime-cli/src/main.rs",
  },
};

describe("managed Cargo artifact boundary", () => {
  test("fresh and rebuilt artifacts keep boolean distinction", () => {
    expect(validateManagedCliArtifact(artifact, cargoArtifactSchema).fresh).toBe(true);
    expect(validateManagedCliArtifact({ ...artifact, fresh: false }, cargoArtifactSchema).fresh).toBe(false);
  });

  test("missing, boolean and unauthorized selected features reject", () => {
    for (const features of [undefined, true, ["unauthorized"], ["x", "x"]]) {
      expect(() => validateManagedCliArtifact({ ...artifact, features }, cargoArtifactSchema)).toThrow();
    }
  });

  test("profile type, domain, test mode and extra fields reject", () => {
    for (const profile of [
      undefined,
      true,
      { ...artifact.profile, test: true },
      { ...artifact.profile, debuginfo: true },
      { ...artifact.profile, debuginfo: 3 },
      { ...artifact.profile, opt_level: "9" },
      { ...artifact.profile, extra: true },
    ]) {
      expect(() => validateManagedCliArtifact({ ...artifact, profile }, cargoArtifactSchema)).toThrow();
    }
  });

  test("external Cargo supported debug domains retain strict managed configuration", () => {
    for (const debuginfo of [null, 0, 1, 2, "line-directives-only", "line-tables-only"] as const) {
      expect(
        validateManagedCliArtifact(
          { ...artifact, profile: { ...artifact.profile, debuginfo } },
          cargoArtifactSchema,
        ).profile.debuginfo,
      ).toBe(debuginfo);
    }
  });
});
