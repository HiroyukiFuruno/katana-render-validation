import { expect, test } from "bun:test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileSha256 } from "./file-records";
import { stageRustFactsGitInputs } from "./rust-facts-git-inputs";

function withGitDependency(testFixture: (fixture: ReturnType<typeof gitDependency>) => void): void {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "rust-facts-git-")));
  try {
    testFixture(gitDependency(root));
  } finally {
    fs.rmSync(root, { recursive: true });
  }
}

function gitDependency(root: string) {
  const dependency = path.join(root, "dependency");
  const owner = path.join(root, "owner");
  fs.mkdirSync(owner);
  fs.mkdirSync(path.join(dependency, "src"), { recursive: true });
  const manifest_path = path.join(dependency, "Cargo.toml");
  fs.writeFileSync(manifest_path, '[package]\nname = "dependency"\nversion = "0.1.0"\n');
  const sourceFile = path.join(dependency, "src", "lib.rs");
  fs.writeFileSync(sourceFile, "pub fn render() {}\n");
  const git = (...args: string[]) => execFileSync("git", ["-C", dependency, ...args]);
  git("init", "--quiet");
  git("add", "--", "Cargo.toml", "src/lib.rs");
  git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "--quiet", "-m", "Input fixture");
  const revision = git("rev-parse", "HEAD").toString("ascii").trim();
  const repository = "https://example.invalid/dependency.git";
  const metadata = { packages: [{
    name: "dependency", source: `git+${repository}?rev=${revision}#${revision}`, manifest_path,
  }] };
  const input = { logical: "runtime/src/lib.rs", package: "dependency", source: "src/lib.rs", repository, revision };
  return { root, owner, sourceFile, metadata, input };
}

test("shared Rust facts inputs retain the selected Cargo revision and exact bytes", () => {
  withGitDependency(({ owner, sourceFile, metadata, input }) => {
    const expected = [{
      logical: input.logical,
      path: `target/rust-facts-git/dependency/${input.revision}/src/lib.rs`,
      sha256: fileSha256(sourceFile),
    }];
    expect(stageRustFactsGitInputs(owner, metadata, [input])).toEqual(expected);
    expect(stageRustFactsGitInputs(owner, metadata, [input])).toEqual(expected);
    fs.appendFileSync(path.join(owner, expected[0]!.path), "// changed\n");
    expect(() => stageRustFactsGitInputs(owner, metadata, [input])).toThrow("source snapshot differs");
  });
});

test("shared Rust facts inputs reject the wrong metadata revision and dirty source", () => {
  withGitDependency(({ owner, sourceFile, metadata, input }) => {
    expect(() => stageRustFactsGitInputs(owner, metadata, [{ ...input, revision: "0".repeat(40) }]))
      .toThrow("metadata does not select");
    fs.appendFileSync(sourceFile, "// dirty\n");
    expect(() => stageRustFactsGitInputs(owner, metadata, [input])).toThrow("source differs from Git");
  });
});

test("shared Rust facts inputs reject traversal and a symbolic staging directory", () => {
  withGitDependency(({ root, owner, metadata, input }) => {
    expect(() => stageRustFactsGitInputs(owner, metadata, [{ ...input, source: "src/../Cargo.toml" }]))
      .toThrow("source path is invalid");
    fs.symlinkSync(root, path.join(owner, "target"), "junction");
    expect(() => stageRustFactsGitInputs(owner, metadata, [input])).toThrow("directory is not canonical");
  });
});
