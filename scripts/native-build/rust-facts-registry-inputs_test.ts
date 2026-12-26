import { expect, test } from "bun:test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { sha256 } from "./file-records";
import { stageRustFactsRegistryInputs } from "./rust-facts-registry-inputs";

function registryFixture(root: string) {
  const index = "index.crates.io-1.0.0";
  const packageName = "fixture-render-support";
  const version = "1.2.3";
  const packageDirectory = path.join(root, "registry", "src", index, `${packageName}-${version}`);
  const cacheDirectory = path.join(root, "registry", "cache", index);
  fs.mkdirSync(path.join(packageDirectory, "src"), { recursive: true });
  fs.mkdirSync(cacheDirectory, { recursive: true });
  const sources = [
    ["src/lib.rs", 'pub fn render() -> &\'static str { "fixture" }\n'],
    ["src/geometry.rs", "pub fn bounds() -> (u32, u32) { (300, 150) }\n"],
  ] as const;
  for (const [relative, source] of sources)
    fs.writeFileSync(path.join(packageDirectory, relative), source);
  const archive = Buffer.from("fixture crate archive bytes\n");
  fs.writeFileSync(path.join(cacheDirectory, `${packageName}-${version}.crate`), archive);
  fs.writeFileSync(
    path.join(packageDirectory, "Cargo.toml"),
    `[package]\nname = "${packageName}"\nversion = "${version}"\n`,
  );
  fs.writeFileSync(
    path.join(root, "Cargo.lock"),
    `version = 4\n\n[[package]]\nname = "${packageName}"\nversion = "${version}"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\nchecksum = "${sha256(archive)}"\n`,
  );
  const metadata = {
    packages: [
      {
        name: packageName,
        version,
        source: "registry+https://github.com/rust-lang/crates.io-index",
        manifest_path: path.join(packageDirectory, "Cargo.toml"),
      },
    ],
  };
  const rustInputs = sources.map(([relative, source]) => ({
    logical: `fixture/${relative}`,
    path: `target/rust-facts-registry/${packageName}/${version}/${relative}`,
    sha256: sha256(Buffer.from(source)),
  }));
  return { root, packageDirectory, sources, metadata, rustInputs };
}

test("registry inputs stage two files from one locked crates.io package idempotently", () => {
  withRegistry((fixture) => {
    const before = fixture.sources.map(([relative]) =>
      fs.readFileSync(path.join(fixture.packageDirectory, relative), "utf8"),
    );
    stageRustFactsRegistryInputs(fixture.root, fixture.metadata, fixture.rustInputs);
    stageRustFactsRegistryInputs(fixture.root, fixture.metadata, fixture.rustInputs);
    expect(
      fixture.sources.map(([relative]) =>
        fs.readFileSync(path.join(fixture.packageDirectory, relative), "utf8"),
      ),
    ).toEqual(before);
    const staged = fixture.rustInputs.map((input) =>
      fs.readFileSync(path.join(fixture.root, input.path), "utf8"),
    );
    expect(staged).toEqual(before);
  });
});

function withRegistry(run: (fixture: ReturnType<typeof registryFixture>) => void) {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "rust-facts-registry-")));
  try {
    run(registryFixture(root));
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

test("a previous release in the owner profile is rejected before staging", () => {
  withRegistry(({ root, metadata, rustInputs }) => {
    const previous = rustInputs.map((input) => ({
      ...input,
      path: input.path.replace("/1.2.3/", "/1.2.2/"),
    }));
    expect(() => stageRustFactsRegistryInputs(root, metadata, previous)).toThrow(
      "Rust facts Cargo metadata and lock must select crates.io fixture-render-support-1.2.2",
    );
    expect(fs.existsSync(path.join(root, "target"))).toBe(false);
  });
});
