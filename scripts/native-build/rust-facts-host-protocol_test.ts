import { afterAll, expect, test } from "bun:test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  assertHostPhysicalRecord,
  createRustFactsHostAttemptDirectory,
  hostBuildOutputRecord,
  hostEnvironmentDigest,
  hostFileRecord,
  rustFactsHostArtifactName,
  rustFactsHostArtifactPath,
} from "./rust-facts-host-protocol";

const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "rust-facts-host-protocol-")));
afterAll(() => fs.rmSync(root, { recursive: true, force: true }));

test("artifact names retain the fixed mathjax binary contract", () => {
  const digest = "a".repeat(64);
  expect(rustFactsHostArtifactName(digest, "linux")).toBe(`mathjax_consumer_facts-${digest}`);
  expect(rustFactsHostArtifactName(digest, "win32")).toBe(`mathjax_consumer_facts-${digest}.exe`);
});

test("artifact paths are confined below the receipt root", () => {
  const receipt = path.join(root, "tmp/quality/rust-facts-host/current/receipt.json");
  const attempt = "00000000-0000-4000-8000-000000000001";
  const artifact = rustFactsHostArtifactPath(root, receipt, attempt, "b".repeat(64));
  expect(artifact).toBe(
    path.join(
      root,
      "tmp/quality/rust-facts-host/current",
      `attempt-${attempt}`,
      `mathjax_consumer_facts-${"b".repeat(64)}`,
    ),
  );
  expect(() => rustFactsHostArtifactPath(root, path.join(root, "outside.json"), attempt, "b".repeat(64))).toThrow(
    "unsafe Rust facts host artifact identity",
  );
});

test("physical file records reject byte changes", () => {
  const file = path.join(root, "input.txt");
  fs.writeFileSync(file, "before\n");
  const record = hostFileRecord(file);
  expect(() => assertHostPhysicalRecord(record)).not.toThrow();
  fs.writeFileSync(file, "after\n");
  expect(() => assertHostPhysicalRecord(record)).toThrow("physical proof changed");
});

test("build output records retain mode and physical identity", () => {
  const file = path.join(root, "target", "debug", "mathjax_consumer_facts");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, "binary fixture\n", { mode: 0o755 });
  const record = hostBuildOutputRecord(file);
  expect(record.path).toBe(file);
  expect(record.mode).toBe(0o755);
  expect(record.device).toMatch(/^\d+$/u);
  expect(record.inode).toMatch(/^\d+$/u);
});

test("attempt directory creation preserves the receipt hierarchy", () => {
  const receipt = path.join(root, "tmp/quality/rust-facts-host/current/receipt.json");
  const attempt = "00000000-0000-4000-8000-000000000002";
  const directory = createRustFactsHostAttemptDirectory(root, receipt, attempt);
  expect(directory).toBe(
    path.join(root, "tmp/quality/rust-facts-host/current", `attempt-${attempt}`),
  );
  expect(fs.realpathSync(directory)).toBe(directory);
});

test("selected host environment digest changes when a selected input changes", () => {
  const first = hostEnvironmentDigest(root, { ...process.env, SOURCE_DATE_EPOCH: "1" });
  const second = hostEnvironmentDigest(root, { ...process.env, SOURCE_DATE_EPOCH: "2" });
  expect(first).toMatch(/^[a-f0-9]{64}$/u);
  expect(second).toMatch(/^[a-f0-9]{64}$/u);
  expect(second).not.toBe(first);
});
