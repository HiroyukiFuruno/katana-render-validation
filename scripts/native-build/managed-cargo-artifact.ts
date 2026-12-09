import type { createManagedBuildInputSchemas } from "./managed-input-schemas";
import { same } from "./owned-process";

export type CargoArtifactSchema = ReturnType<
  typeof createManagedBuildInputSchemas
>["cargoArtifactSchema"];

export function validateManagedCliArtifact(value: unknown, cargoArtifactSchema: CargoArtifactSchema) {
  const artifact = cargoArtifactSchema.parse(value);
  same(artifact.features, [], "CLI artifact selected features");
  return artifact;
}
