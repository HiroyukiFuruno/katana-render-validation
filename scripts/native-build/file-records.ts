import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import type { JsonValue } from "../browser/json-types";

export { type JsonValue } from "../browser/json-types";

export interface FileRecord {
  path: string;
  sha256: string;
  size: number;
}

export interface BuildSourceManifest {
  schema: "krr-native-build-source-manifest-v1";
  digest: string;
  files: FileRecord[];
}

export function sha256(bytes: Buffer): string {
  return createHash("sha256").update(bytes).digest("hex");
}

export function fileSha256(filePath: string): string {
  return sha256(fs.readFileSync(filePath));
}

export function parseJsonValue(serialized: string, label: string): JsonValue {
  const parsed = JSON.parse(serialized) as JsonValue;
  if (!isJsonValue(parsed)) throw new Error(`${label} is not a JSON value`);
  return parsed;
}

export function parseSourceManifest(manifestPath: string): BuildSourceManifest {
  return parseSourceManifestValue(
    parseJsonValue(fs.readFileSync(manifestPath, "utf8"), "build source manifest"),
  );
}

export function parseSourceManifestValue(value: JsonValue): BuildSourceManifest {
  const root = objectValue(value, "build source manifest");
  if (
    stringValue(root.schema, "source manifest schema") !== "krr-native-build-source-manifest-v1"
  ) {
    throw new Error("Native build source manifest has an unsupported schema");
  }
  const files = fileRecordArray(root.files, "source manifest files");
  const sorted = [...files].sort((left, right) =>
    Buffer.compare(Buffer.from(left.path, "utf8"), Buffer.from(right.path, "utf8")),
  );
  if (
    !sameFileRecords(files, sorted) ||
    new Set(files.map((item) => item.path)).size !== files.length
  ) {
    throw new Error("Native build source manifest paths are not unique and sorted");
  }
  const digest = shaField(root.digest, "source manifest digest");
  if (digestFileRecords(files) !== digest) {
    throw new Error("Native build source manifest digest is invalid");
  }
  return { schema: "krr-native-build-source-manifest-v1", digest, files };
}

export function digestFileRecords(records: FileRecord[]): string {
  const material = records.map((item) => `${item.path}\0${item.sha256}\0${item.size}\n`).join("");
  return sha256(Buffer.from(material, "utf8"));
}

export function digestStringRecord(record: { [key: string]: string }): string {
  const canonical = JSON.stringify(
    Object.fromEntries(
      Object.entries(record).sort(([left], [right]) => (left < right ? -1 : left > right ? 1 : 0)),
    ),
  );
  return sha256(Buffer.from(canonical, "utf8"));
}

export function verifyFileRecord(item: FileRecord, label: string): void {
  const actualPath = canonicalRegularFile(item.path, label);
  if (actualPath !== item.path || fileSha256(actualPath) !== item.sha256) {
    throw new Error(`${label} changed after its receipt was written`);
  }
  if (fs.statSync(actualPath).size !== item.size) {
    throw new Error(`${label} size changed after its receipt was written`);
  }
}

export function canonicalRegularFile(filePath: string, label: string): string {
  if (!path.isAbsolute(filePath) || path.resolve(filePath) !== filePath) {
    throw new Error(`${label} path is not absolute and canonical`);
  }
  const stats = fs.lstatSync(filePath);
  if (!stats.isFile() || !isCanonicalFileName(filePath, stats.nlink)) {
    throw new Error(`${label} is not a canonical regular file`);
  }
  return filePath;
}

function isCanonicalFileName(filePath: string, linkCount: number): boolean {
  if (fs.realpathSync(filePath) === filePath) return true;
  if (process.platform !== "darwin" || linkCount < 2) return false;
  // Bun は macOS で同じ inode を指す別のハードリンク名を返すことがある。
  const parent = path.dirname(filePath);
  return (
    fs.realpathSync(parent) === parent && fs.readdirSync(parent).includes(path.basename(filePath))
  );
}

export function sameFileRecords(left: FileRecord[], right: FileRecord[]): boolean {
  return (
    left.length === right.length &&
    left.every((item, index) => {
      const other = right[index];
      return (
        other !== undefined &&
        item.path === other.path &&
        item.sha256 === other.sha256 &&
        item.size === other.size
      );
    })
  );
}

export function fileRecord(value: JsonValue | undefined, label: string): FileRecord {
  const record = objectValue(value, label);
  return {
    path: stringValue(record.path, `${label} path`),
    sha256: shaField(record.sha256, `${label} SHA`),
    size: integerValue(record.size, `${label} size`),
  };
}

export function fileRecordArray(value: JsonValue | undefined, label: string): FileRecord[] {
  if (!Array.isArray(value)) throw new Error(`Invalid ${label}`);
  return value.map((item) => fileRecord(item, label));
}

export function objectValue(value: JsonValue | undefined, label: string): { [key: string]: JsonValue } {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new Error(`Invalid ${label}`);
  }
  return value;
}

export function stringValue(value: JsonValue | undefined, label: string): string {
  if (typeof value !== "string") throw new Error(`Invalid ${label}`);
  return value;
}

export function shaField(value: JsonValue | undefined, label: string): string {
  const result = stringValue(value, label);
  if (!/^[a-f0-9]{64}$/.test(result)) throw new Error(`Invalid ${label}`);
  return result;
}

export function integerValue(value: JsonValue | undefined, label: string): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) {
    throw new Error(`Invalid ${label}`);
  }
  return value;
}

function isJsonValue(value: JsonValue): boolean {
  if (
    value === null ||
    typeof value === "string" ||
    typeof value === "boolean" ||
    (typeof value === "number" && Number.isFinite(value))
  ) {
    return true;
  }
  if (Array.isArray(value)) return value.every(isJsonValue);
  if (typeof value !== "object") return false;
  return Object.values(value).every(isJsonValue);
}
