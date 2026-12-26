import os from "node:os";
import path from "node:path";

export interface ReferenceCacheInputs {
  renderer: string;
  fixture: string;
  fixtureSha256: string;
  inventorySha256: string;
  assets: Record<string, string>;
  environment: Record<string, string>;
  slot: Record<string, string>;
}
export interface ReferenceCacheFile {
  name: string;
  source: string;
}
export function defaultReferenceCacheRoot(home = os.homedir()): string {
  return path.join(home, ".cache", "katana", "reference-images", "v1");
}
export class ReferenceCacheBusy extends Error {
  constructor() {
    super("reference cache is busy");
    this.name = "ReferenceCacheBusy";
  }
}
export type ReferenceCacheOperation =
  | { op: "key"; inputs: ReferenceCacheInputs }
  | {
      op: "publish";
      inputs: ReferenceCacheInputs;
      files: ReferenceCacheFile[];
      protectedKeys: string[];
      key?: string;
    }
  | {
      op: "materialize";
      inputs: ReferenceCacheInputs;
      destination: string;
      expectedFiles: readonly string[];
      key?: string;
    }
  | { op: "prune"; maxBytes: number; protectedKeys: string[] }
  | { op: "retain"; slot: Record<string, string>; currentKey: string; protectedKeys: string[] };
export type ReferenceCacheResult = boolean | string | string[];

export class OfficialReferenceCache {
  constructor(
    private readonly root = process.env.KATANA_REFERENCE_CACHE_DIR ?? defaultReferenceCacheRoot(),
  ) {}
  async key(inputs: ReferenceCacheInputs): Promise<string> {
    const result = await this.runBatch([{ op: "key", inputs }]);
    if (typeof result[0] !== "string")
      throw new Error("reference cache key response type mismatch");
    return result[0];
  }
  async publish(
    inputs: ReferenceCacheInputs,
    files: ReferenceCacheFile[],
    protectedKeys: readonly string[],
    key?: string,
  ): Promise<boolean> {
    if (new Set(protectedKeys).size !== protectedKeys.length)
      throw new Error("publish protectedKeys must be unique");
    const result = await this.runBatch([
      { op: "publish", ...(key === undefined ? {} : { key }), inputs, files, protectedKeys },
    ]);
    if (typeof result[0] !== "boolean")
      throw new Error("reference cache publish response type mismatch");
    return result[0];
  }
  async materialize(
    inputs: ReferenceCacheInputs,
    destination: string,
    expectedFiles: readonly string[],
    key?: string,
  ): Promise<boolean> {
    if (
      !path.isAbsolute(destination) ||
      expectedFiles.length === 0 ||
      new Set(expectedFiles).size !== expectedFiles.length
    ) {
      throw new Error("materialize requires a fresh absolute destination and unique expectedFiles");
    }
    const result = await this.runBatch([
      {
        op: "materialize",
        ...(key === undefined ? {} : { key }),
        inputs,
        destination,
        expectedFiles,
      },
    ]);
    if (typeof result[0] !== "boolean")
      throw new Error("reference cache materialize response type mismatch");
    return result[0];
  }
  async prune(maxBytes: number, protectedKeys: ReadonlySet<string> = new Set()): Promise<string[]> {
    const result = await this.runBatch([
      { op: "prune", maxBytes, protectedKeys: [...protectedKeys] },
    ]);
    if (!Array.isArray(result[0]) || result[0].some((value) => typeof value !== "string"))
      throw new Error("invalid cache prune response");
    return result[0] as string[];
  }
  async retain(
    slot: Record<string, string>,
    currentKey: string,
    protectedKeys: ReadonlySet<string> = new Set(),
  ): Promise<string[]> {
    const result = await this.runBatch([
      { op: "retain", slot, currentKey, protectedKeys: [...protectedKeys] },
    ]);
    if (!Array.isArray(result[0]) || result[0].some((value) => typeof value !== "string")) {
      throw new Error("invalid cache retain response");
    }
    return result[0] as string[];
  }
  async runBatch(operations: readonly ReferenceCacheOperation[]): Promise<ReferenceCacheResult[]> {
    const child = Bun.spawn(
      ["python3", path.join(import.meta.dir, "reference_cache.py"), "--root", this.root],
      { stdin: "pipe", stdout: "pipe", stderr: "pipe" },
    );
    child.stdin.write(JSON.stringify({ operations }));
    child.stdin.end();
    const [stdout, stderr, exitCode] = await Promise.all([
      child.stdout.text(),
      child.stderr.text(),
      child.exited,
    ]);
    let response: unknown;
    try {
      response = JSON.parse(stdout);
    } catch {
      throw new Error(`reference cache owner returned invalid JSON (exit ${exitCode})`);
    }
    if (!response || typeof response !== "object" || !("ok" in response)) {
      throw new Error("reference cache owner response schema mismatch");
    }
    const value = response as { ok: unknown; results?: unknown; error?: unknown };
    if (value.ok !== true) {
      if (exitCode === 75) throw new ReferenceCacheBusy();
      throw new Error(`reference cache owner failed (exit ${exitCode})`, {
        cause:
          typeof value.error === "string" ? value.error : "owner returned an unclassified error",
      });
    }
    if (!Array.isArray(value.results) || value.results.length !== operations.length) {
      throw new Error("reference cache owner result count mismatch");
    }
    if (exitCode !== 0 || stderr.length > 0) {
      throw new Error("reference cache owner emitted an unexpected process result", {
        cause: stderr.length > 0 ? stderr : `exit ${exitCode}`,
      });
    }
    const results = value.results as unknown[];
    results.forEach((result, index) => {
      const operation = operations[index]?.op;
      if (operation === "key" && (typeof result !== "string" || !/^[a-f0-9]{64}$/u.test(result)))
        throw new Error("reference cache key result type mismatch");
      if ((operation === "publish" || operation === "materialize") && typeof result !== "boolean")
        throw new Error(`reference cache ${String(operation)} result type mismatch`);
      if (
        (operation === "prune" || operation === "retain") &&
        (!Array.isArray(result) || result.some((item) => typeof item !== "string"))
      )
        throw new Error(`reference cache ${operation} result type mismatch`);
    });
    return results as ReferenceCacheResult[];
  }
}
