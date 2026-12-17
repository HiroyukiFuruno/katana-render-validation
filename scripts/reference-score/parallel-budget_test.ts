import { expect, test } from "bun:test";
import {
  calculateParallelism,
  parseDarwinMemoryFreePercentage,
  readSystemFreeMemoryBytes,
  resolveParallelism,
} from "./parallel-budget";

const gibibyte = 1024 ** 3;

test("uses CPU, memory, groups, and fixture count for the shared limit", () => {
  expect(
    calculateParallelism({
      availableParallelism: 12,
      totalMemoryBytes: 96 * gibibyte,
      freeMemoryBytes: 80 * gibibyte,
      activeGroups: 2,
      fixtureCount: 20,
    }),
  ).toBe(6);
  expect(
    calculateParallelism({
      availableParallelism: 12,
      totalMemoryBytes: 96 * gibibyte,
      freeMemoryBytes: 1 * gibibyte,
      activeGroups: 2,
      fixtureCount: 20,
    }),
  ).toBe(1);
});

test("rejects explicit parallelism above the measured limit", () => {
  const input = {
    availableParallelism: 8,
    totalMemoryBytes: 32 * gibibyte,
    freeMemoryBytes: 32 * gibibyte,
    activeGroups: 2,
  };
  expect(resolveParallelism("auto", 20, input)).toBe(4);
  expect(resolveParallelism("3", 20, input)).toBe(3);
  expect(() => resolveParallelism("5", 20, input)).toThrow("auto limit (4)");
});

test("keeps at least one worker under low available memory", () => {
  expect(
    calculateParallelism({
      availableParallelism: 2,
      totalMemoryBytes: 8 * gibibyte,
      freeMemoryBytes: 0,
      activeGroups: 1,
      fixtureCount: 2,
    }),
  ).toBe(1);
});

test("parses macOS pressure and falls back on errors", () => {
  expect(parseDarwinMemoryFreePercentage("System-wide memory free percentage: 59%\n")).toBe(0.59);
  expect(
    readSystemFreeMemoryBytes("darwin", 100, 7, () => "System-wide memory free percentage: 25%"),
  ).toBe(25);
  expect(
    readSystemFreeMemoryBytes("linux", 100, 7, () => {
      throw new Error("should not run");
    }),
  ).toBe(7);
  expect(readSystemFreeMemoryBytes("darwin", 100, 7, () => "unavailable")).toBe(7);
  expect(() => parseDarwinMemoryFreePercentage("invalid")).toThrow("invalid");
});

test("rejects invalid groups and machine values", () => {
  const base = {
    availableParallelism: 2,
    totalMemoryBytes: 8 * gibibyte,
    freeMemoryBytes: 8 * gibibyte,
    fixtureCount: 2,
  };
  expect(() => calculateParallelism({ ...base, activeGroups: 3 })).toThrow("activeGroups");
  expect(() => calculateParallelism({ ...base, activeGroups: 1, totalMemoryBytes: -1 })).toThrow(
    "totalMemoryBytes",
  );
  expect(() => resolveParallelism("0", 2, { ...base, activeGroups: 1 })).toThrow(
    "positive integer",
  );
});
