import { execFileSync } from "node:child_process";
import path from "node:path";
import { canonicalRegularFile } from "./file-records";

export interface FontEnvironment {
  schema: "krr-font-environment-v1";
  cacheable: boolean;
  platform: string;
  inventorySha256: string;
  recordCount: number;
  missReasons: string[];
  pythonVersion: string;
  pythonExecutableSha256?: string;
}

export function captureFontEnvironment(repositoryRoot: string): FontEnvironment {
  const script = canonicalRegularFile(
    path.join(import.meta.dir, "../release/native_coverage_result_cli.py"),
    "shared font environment command",
  );
  const output = execFileSync(
    "python3",
    [script, "--repo", repositoryRoot, "font-context"],
    { cwd: repositoryRoot, encoding: "utf8" },
  );
  const value: unknown = JSON.parse(output);
  if (!isFontEnvironment(value)) throw new Error("invalid font environment context");
  return value;
}

export function isFontEnvironment(value: unknown): value is FontEnvironment {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return false;
  const environment = value as Record<string, unknown>;
  return (
    environment.schema === "krr-font-environment-v1" &&
    typeof environment.cacheable === "boolean" &&
    typeof environment.platform === "string" &&
    (environment.cacheable
      ? /^[0-9a-f]{64}$/.test(String(environment.inventorySha256))
      : environment.inventorySha256 === "unavailable" ||
        /^[0-9a-f]{64}$/.test(String(environment.inventorySha256))) &&
    typeof environment.recordCount === "number" &&
    Number.isSafeInteger(environment.recordCount) &&
    environment.recordCount >= 0 &&
    Array.isArray(environment.missReasons) &&
    environment.missReasons.every((reason) => typeof reason === "string") &&
    typeof environment.pythonVersion === "string" &&
    (environment.cacheable
      ? environment.recordCount > 0 &&
        environment.missReasons.length === 0 &&
        /^[0-9a-f]{64}$/.test(String(environment.pythonExecutableSha256))
      : environment.pythonExecutableSha256 === undefined ||
        /^[0-9a-f]{64}$/.test(String(environment.pythonExecutableSha256)))
  );
}
