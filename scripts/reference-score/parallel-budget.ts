import { execFileSync } from "node:child_process";
import os from "node:os";

export const MEMORY_RESERVE_BYTES = 4 * 1024 ** 3;
export const WORKER_MEMORY_BYTES = 0.5 * 1024 ** 3;

export function parseDarwinMemoryFreePercentage(output: string): number {
  const match = output.match(/System-wide memory free percentage:\s*([0-9]+(?:\.[0-9]+)?)%/i);
  const percentage = match === null ? NaN : Number(match[1]);
  if (!Number.isFinite(percentage) || percentage < 0 || percentage > 100) {
    throw new Error("memory_pressure free percentage is invalid");
  }
  return percentage / 100;
}

export function readSystemFreeMemoryBytes(
  platform = process.platform,
  totalMemoryBytes = os.totalmem(),
  fallback = os.freemem(),
  read = (): string => execFileSync("memory_pressure", { encoding: "utf8" }),
): number {
  if (platform !== "darwin") return fallback;
  try {
    return totalMemoryBytes * parseDarwinMemoryFreePercentage(read());
  } catch (error) {
    console.warn(
      `memory_pressure unavailable; using os.freemem(): ${error instanceof Error ? error.message : String(error)}`,
    );
    return fallback;
  }
}

export interface ParallelismInputs {
  availableParallelism: number;
  totalMemoryBytes: number;
  freeMemoryBytes: number;
  activeGroups: number;
  fixtureCount: number;
}

function positive(value: number, name: string): void {
  if (!Number.isInteger(value) || value < 1) throw new Error(`${name} must be a positive integer`);
}

export function calculateParallelism(input: ParallelismInputs): number {
  positive(input.availableParallelism, "availableParallelism");
  positive(input.activeGroups, "activeGroups");
  positive(input.fixtureCount, "fixtureCount");
  if (input.activeGroups > input.availableParallelism) {
    throw new Error("activeGroups must not exceed the CPU worker budget");
  }
  if (!Number.isFinite(input.totalMemoryBytes) || input.totalMemoryBytes < 0) {
    throw new Error("totalMemoryBytes must be non-negative");
  }
  if (!Number.isFinite(input.freeMemoryBytes) || input.freeMemoryBytes < 0) {
    throw new Error("freeMemoryBytes must be non-negative");
  }
  const cpu = Math.max(1, Math.floor(input.availableParallelism / input.activeGroups));
  const pool = Math.min(
    input.totalMemoryBytes / 3,
    Math.max(0, input.freeMemoryBytes - MEMORY_RESERVE_BYTES),
  );
  const memory = Math.max(1, Math.floor(pool / (WORKER_MEMORY_BYTES * input.activeGroups)));
  return Math.min(input.fixtureCount, cpu, memory);
}

export function resolveParallelism(
  requested: "auto" | string,
  fixtureCount: number,
  input: Omit<ParallelismInputs, "fixtureCount">,
): number {
  positive(fixtureCount, "fixtureCount");
  const limit = calculateParallelism({ ...input, fixtureCount: Number.MAX_SAFE_INTEGER });
  if (requested === "auto") return Math.min(fixtureCount, limit);
  const value = Number(requested);
  positive(value, "parallelism");
  if (value > limit) throw new Error(`parallelism must not exceed auto limit (${limit})`);
  return Math.min(fixtureCount, value);
}

export function systemParallelismInputs(fixtureCount: number, activeGroups = 1): ParallelismInputs {
  return {
    availableParallelism: os.availableParallelism(),
    totalMemoryBytes: os.totalmem(),
    freeMemoryBytes: readSystemFreeMemoryBytes(),
    activeGroups,
    fixtureCount,
  };
}
