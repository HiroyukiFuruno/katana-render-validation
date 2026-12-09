import { expect, test } from "bun:test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileSha256 } from "./file-records";
import { verifyManagedArtifactRolePins } from "./raw-fd";

test("managed artifact roles reject aliasing paths while preserving distinct files", () => {
  const directory = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "krr-role-unit-")));
  try {
    const first = path.join(directory, "first");
    const second = path.join(directory, "second");
    fs.writeFileSync(first, "same bytes");
    fs.writeFileSync(second, "same bytes");
    const record = (name: string) => ({
      path: name,
      sha256: fileSha256(name),
      size: fs.statSync(name).size,
    });
    verifyManagedArtifactRolePins([record(first), record(second)], directory);
    const alias = path.join(directory, "hard-alias");
    fs.linkSync(first, alias);
    expect(() => verifyManagedArtifactRolePins([record(first), record(alias)], directory)).toThrow(
      /aliases inode/,
    );
    const symbolic = path.join(directory, "symlink");
    fs.symlinkSync(first, symbolic);
    expect(() => verifyManagedArtifactRolePins([record(symbolic)], directory)).toThrow();
    expect(() =>
      verifyManagedArtifactRolePins([record(first)], path.join(directory, "other")),
    ).toThrow(/outside owned attempt/);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});
