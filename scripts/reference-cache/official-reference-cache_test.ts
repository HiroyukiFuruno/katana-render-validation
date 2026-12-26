import { expect, test } from "bun:test";
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { OfficialReferenceCache, ReferenceCacheBusy } from "./official-reference-cache";

const inputs = {
  renderer: "drawio",
  fixture: "basic/a",
  fixtureSha256: "a".repeat(64),
  inventorySha256: "b".repeat(64),
  assets: { js: "c".repeat(64) },
  environment: { browser: "d".repeat(64) },
  slot: { renderer: "drawio", fixture: "basic/a", environment: "test" },
};
function fixture() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "reference-cache-adapter-"));
  fs.writeFileSync(path.join(root, "a.png"), "reference");
  return root;
}
function key(value: unknown = inputs): string {
  const canonical = (value: unknown): string =>
    value === null || typeof value !== "object"
      ? JSON.stringify(value)
      : Array.isArray(value)
        ? `[${value.map(canonical).join(",")}]`
        : `{${Object.keys(value as Record<string, unknown>)
            .sort()
            .map(
              (name) =>
                `${JSON.stringify(name)}:${canonical((value as Record<string, unknown>)[name])}`,
            )
            .join(",")}}`;
  return createHash("sha256").update(canonical(value)).digest("hex");
}

test("publishes and materializes through the real Python owner", async () => {
  const root = fixture();
  try {
    const cache = new OfficialReferenceCache(path.join(root, "cache"));
    expect(await cache.key(inputs)).toMatch(/^[a-f0-9]{64}$/u);
    await cache.publish(inputs, [{ name: "a.png", source: path.join(root, "a.png") }], [], key());
    const destination = path.join(root, "pairs");
    expect(await cache.materialize(inputs, destination, ["a.png"], key())).toBe(true);
    expect(fs.readFileSync(path.join(destination, "a.png"), "utf8")).toBe("reference");
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("supports several operations in one owner batch and rejects inventory errors", async () => {
  const root = fixture();
  try {
    const cache = new OfficialReferenceCache(path.join(root, "cache"));
    const operations = Array.from({ length: 4 }, (_, index) => {
      const name = `a-${index}.png`;
      return {
        op: "publish" as const,
        inputs: { ...inputs, fixture: name },
        files: [{ name, source: path.join(root, "a.png") }],
        protectedKeys: [],
      };
    });
    expect(await cache.runBatch(operations)).toEqual([true, true, true, true]);
    await expect(cache.materialize(inputs, path.join(root, "bad"), [])).rejects.toThrow();
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("reports a live owner lock without waiting", async () => {
  const root = fixture();
  const lock = path.join(root, "cache", ".cache.lock");
  try {
    fs.mkdirSync(path.dirname(lock), { recursive: true });
    const holder = Bun.spawn(["python3", path.join(import.meta.dir, "cache_lock.py"), lock], {
      stdin: "pipe",
      stdout: "pipe",
    });
    const reader = holder.stdout.getReader();
    await reader.read();
    reader.releaseLock();
    await expect(
      new OfficialReferenceCache(path.join(root, "cache")).publish(
        inputs,
        [{ name: "a.png", source: path.join(root, "a.png") }],
        [],
        key(),
      ),
    ).rejects.toBeInstanceOf(ReferenceCacheBusy);
    holder.stdin.end();
    await holder.exited;
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("preserves a real owner validation failure without exposing raw paths", async () => {
  const root = fixture();
  try {
    const cache = new OfficialReferenceCache(path.join(root, "cache"));
    try {
      await cache.publish(inputs, [{ name: "a.png", source: "relative.png" }], []);
      throw new Error("expected owner validation failure");
    } catch (error) {
      expect(error).toBeInstanceOf(Error);
      expect((error as Error).message).toMatch(/owner failed/);
      expect((error as Error).cause).toMatch(/absolute path/);
    }
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("retains the current slot generation and honors protected keys", async () => {
  const root = fixture();
  try {
    const cache = new OfficialReferenceCache(path.join(root, "cache"));
    const slot = { renderer: "drawio", fixture: "basic", environment: "test" };
    const previousInputs = { ...inputs, fixture: "previous", slot };
    const currentInputs = { ...inputs, fixture: "current", slot };
    const previousKey = key(previousInputs);
    const currentKey = key(currentInputs);
    await cache.publish(
      previousInputs,
      [{ name: "previous.png", source: path.join(root, "a.png") }],
      [],
      previousKey,
    );
    await cache.publish(
      currentInputs,
      [{ name: "current.png", source: path.join(root, "a.png") }],
      [],
      currentKey,
    );
    expect(await cache.retain(slot, currentKey, new Set([previousKey]))).toEqual([]);
    expect(await cache.retain(slot, currentKey)).toEqual([previousKey]);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});
