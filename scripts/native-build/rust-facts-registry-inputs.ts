import fs from "node:fs";
import path from "node:path";
import { z } from "zod";
import { canonicalRegularFile, fileSha256, sha256 } from "./file-records";

type OwnerInput = Readonly<{ logical: string; path: string; sha256?: string }>;

const registry = "registry+https://github.com/rust-lang/crates.io-index";
const packageIdentity = z.object({
  name: z.string(),
  version: z.string(),
  source: z.string().nullable().optional(),
});
const cargoMetadata = z.object({
  packages: z.array(packageIdentity.extend({ manifest_path: z.string() })),
});
const cargoLock = z.object({
  package: z.array(packageIdentity.extend({ checksum: z.string().optional() })),
});

function writeSnapshot(root: string, relative: string, bytes: Buffer): void {
  const parts = relative.split("/");
  let parent = root;
  for (const part of parts.slice(0, -1)) {
    parent = path.join(parent, part);
    try {
      fs.mkdirSync(parent);
    } catch (error) {
      if (!(error instanceof Error) || !("code" in error) || error.code !== "EEXIST") throw error;
    }
    if (!fs.lstatSync(parent).isDirectory() || fs.realpathSync(parent) !== parent) {
      throw new Error(`Rust facts snapshot directory is not canonical: ${parent}`);
    }
  }
  const destination = path.join(root, relative);
  try {
    fs.writeFileSync(destination, bytes, { flag: "wx" });
  } catch (error) {
    if (!(error instanceof Error) || !("code" in error) || error.code !== "EEXIST") throw error;
  }
  if (!fs.readFileSync(canonicalRegularFile(destination, "Rust facts snapshot")).equals(bytes)) {
    throw new Error(`Rust facts snapshot differs: ${relative}`);
  }
}

function registryInput(entry: OwnerInput) {
  const match =
    /^target\/rust-facts-registry\/([a-z0-9][a-z0-9-]*)\/(\d+\.\d+\.\d+)\/(src\/(?:[a-zA-Z0-9_-]+\/)*[a-zA-Z0-9_-]+\.rs)$/u.exec(
      entry.path,
    );
  if (!match || !entry.sha256 || !/^[0-9a-f]{64}$/u.test(entry.sha256)) {
    throw new Error(`Rust facts registry input is unpinned: ${entry.logical}`);
  }
  const [, name, version, source] = match;
  if (!name || !version || !source) throw new Error("Rust facts input path is incomplete");
  return { name, version, source, digest: entry.sha256 };
}

function packageDirectory(
  packages: z.infer<typeof cargoMetadata>["packages"],
  lockedPackages: z.infer<typeof cargoLock>["package"],
  name: string,
  version: string,
): string {
  const key = `${name}-${version}`;
  const selected = packages.filter((pkg) => pkg.name === name);
  const locked = lockedPackages.filter((pkg) => pkg.name === name);
  const [resolved] = selected;
  const [lockEntry] = locked;
  if (
    selected.length !== 1 ||
    locked.length !== 1 ||
    !resolved ||
    !lockEntry ||
    resolved.version !== version ||
    resolved.source !== registry ||
    lockEntry.version !== version ||
    lockEntry.source !== registry ||
    !lockEntry.checksum ||
    !/^[0-9a-f]{64}$/u.test(lockEntry.checksum)
  ) {
    throw new Error(`Rust facts Cargo metadata and lock must select crates.io ${key}`);
  }
  const directory = path.dirname(
    canonicalRegularFile(resolved.manifest_path, "Rust facts dependency manifest"),
  );
  const index = path.dirname(directory);
  const src = path.dirname(index);
  const archive = path.join(path.dirname(src), "cache", path.basename(index), `${key}.crate`);
  if (
    path.basename(directory) !== key ||
    path.basename(src) !== "src" ||
    fileSha256(canonicalRegularFile(archive, "Rust facts crate archive")) !== lockEntry.checksum
  ) {
    throw new Error(`Rust facts crate archive differs from Cargo.lock: ${key}`);
  }
  return directory;
}

export function stageRustFactsRegistryInputs(
  root: string,
  metadata: unknown,
  rustInputs: readonly OwnerInput[],
): void {
  if (!path.isAbsolute(root) || fs.realpathSync(root) !== root) {
    throw new Error("Rust facts owner root is not canonical");
  }
  const { packages } = cargoMetadata.parse(metadata);
  const lock = canonicalRegularFile(path.join(root, "Cargo.lock"), "Rust facts Cargo.lock");
  const { package: lockedPackages } = cargoLock.parse(
    Bun.TOML.parse(fs.readFileSync(lock, "utf8")),
  );
  const verifiedPackages = new Map<string, string>();

  for (const entry of rustInputs.filter(
    (input) => input.path.startsWith("target/") || input.sha256,
  )) {
    const { name, version, source, digest } = registryInput(entry);
    const key = `${name}-${version}`;
    let directory = verifiedPackages.get(key);
    if (directory === undefined) {
      directory = packageDirectory(packages, lockedPackages, name, version);
      verifiedPackages.set(key, directory);
    }
    const file = canonicalRegularFile(path.join(directory, source), "Rust facts dependency source");
    const bytes = fs.readFileSync(file);
    if (sha256(bytes) !== digest) {
      throw new Error(
        `Rust facts dependency source differs from the owner profile: ${entry.logical}`,
      );
    }
    writeSnapshot(root, entry.path, bytes);
  }
}
