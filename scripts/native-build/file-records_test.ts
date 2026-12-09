import { expect, test } from "bun:test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  canonicalRegularFile,
  digestFileRecords,
  digestStringRecord,
  fileSha256,
  parseJsonValue,
  parseSourceManifest,
  sha256,
  verifyFileRecord,
  type FileRecord,
} from "katana-render-validation/native-build/file-records";

function temporaryDirectory(): string {
  return fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "katana-file-records-")));
}

test("file records hash path, digest, and size in source-manifest order", () => {
  const records: FileRecord[] = [
    { path: "/repo/a.rs", sha256: "a".repeat(64), size: 12 },
    { path: "/repo/b.rs", sha256: "b".repeat(64), size: 34 },
  ];
  const material = records.map((record) => `${record.path}\0${record.sha256}\0${record.size}\n`).join("");
  expect(digestFileRecords(records)).toBe(sha256(Buffer.from(material, "utf8")));
  expect(digestStringRecord({ z: "last", a: "first" })).toBe(
    digestStringRecord({ a: "first", z: "last" }),
  );
});

test("file records verify canonical bytes and reject mutations", () => {
  const root = temporaryDirectory();
  try {
    const source = path.join(root, "source.rs");
    const alias = path.join(root, "alias.rs");
    fs.writeFileSync(source, "source");
    const record = { path: source, sha256: fileSha256(source), size: 6 };
    expect(canonicalRegularFile(source, "source")).toBe(source);
    expect(() => verifyFileRecord(record, "source")).not.toThrow();
    fs.writeFileSync(source, "changed");
    expect(() => verifyFileRecord(record, "source")).toThrow("changed after its receipt was written");
    fs.symlinkSync(source, alias);
    expect(() => canonicalRegularFile(alias, "source")).toThrow("canonical regular file");
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("source manifest parser preserves exact schema, ordering, and digest guards", () => {
  const root = temporaryDirectory();
  try {
    const firstPath = path.join(root, "a.rs");
    const secondPath = path.join(root, "b.rs");
    fs.writeFileSync(firstPath, "a");
    fs.writeFileSync(secondPath, "bb");
    const files: FileRecord[] = [
      { path: firstPath, sha256: fileSha256(firstPath), size: 1 },
      { path: secondPath, sha256: fileSha256(secondPath), size: 2 },
    ];
    const manifestPath = path.join(root, "manifest.json");
    fs.writeFileSync(
      manifestPath,
      JSON.stringify({ schema: "krr-native-build-source-manifest-v1", digest: digestFileRecords(files), files }),
    );
    expect(parseSourceManifest(manifestPath)).toEqual({
      schema: "krr-native-build-source-manifest-v1",
      digest: digestFileRecords(files),
      files,
    });
    fs.writeFileSync(
      manifestPath,
      JSON.stringify({
        schema: "krr-native-build-source-manifest-v1",
        digest: digestFileRecords(files),
        files: [...files].reverse(),
      }),
    );
    expect(() => parseSourceManifest(manifestPath)).toThrow("not unique and sorted");
    fs.writeFileSync(
      manifestPath,
      JSON.stringify({
        schema: "krr-native-build-source-manifest-v1",
        digest: digestFileRecords(files),
        files: [{ ...files[0], sha256: "not-a-sha" }, files[1]],
      }),
    );
    expect(() => parseSourceManifest(manifestPath)).toThrow("Invalid source manifest files SHA");
    expect(() => parseJsonValue("{\"bad\":NaN}", "manifest")).toThrow();
    fs.writeFileSync(
      manifestPath,
      JSON.stringify({ schema: "wrong", digest: digestFileRecords(files), files }),
    );
    expect(() => parseSourceManifest(manifestPath)).toThrow("unsupported schema");
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});
