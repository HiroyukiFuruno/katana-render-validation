import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { z } from "zod";
import { canonicalRegularFile, sha256 } from "./file-records";

const metadataSchema = z.object({
  packages: z.array(
    z.object({ name: z.string(), source: z.string().nullable(), manifest_path: z.string() }),
  ),
});

export interface RustFactsGitInput {
  readonly logical: string;
  readonly package: string;
  readonly repository: string;
  readonly revision: string;
  readonly source: string;
}

interface RustFactsInputPin {
  logical: string;
  path: string;
  sha256: string;
}

function canonicalDirectory(directory: string): void {
  if (!path.isAbsolute(directory) || !fs.lstatSync(directory).isDirectory() ||
    fs.realpathSync(directory) !== directory)
    throw new Error(`Rust facts source directory is not canonical: ${directory}`);
}

function ensureDirectories(root: string, parts: readonly string[]): string {
  let parent = root;
  for (const part of parts) {
    const directory = path.join(parent, part);
    if (!fs.lstatSync(directory, { throwIfNoEntry: false })) {
      try {
        fs.mkdirSync(directory);
      } catch (error) {
        if (!(error instanceof Error) || !("code" in error) || error.code !== "EEXIST") throw error;
      }
    }
    canonicalDirectory(directory);
    parent = directory;
  }
  return parent;
}

function sourceParts(relative: string): string[] {
  const parts = relative.split("/");
  if (parts.some((part) => !/^[a-zA-Z0-9_-][a-zA-Z0-9_.-]*$/u.test(part)))
    throw new Error(`Rust facts source path is invalid: ${relative}`);
  return parts;
}

function pinnedSource(
  packages: z.infer<typeof metadataSchema>["packages"],
  input: RustFactsGitInput,
  parts: readonly string[],
): Buffer {
  const identity = `git+${input.repository}?rev=${input.revision}#${input.revision}`;
  const found = packages.filter((item) => item.name === input.package && item.source === identity);
  if (found.length !== 1 || !found[0])
    throw new Error(`Rust facts Cargo metadata does not select ${input.package} at ${input.revision}`);
  const directory = path.dirname(canonicalRegularFile(found[0].manifest_path, "Rust facts manifest"));
  canonicalDirectory(directory);
  const git = (...args: string[]) =>
    execFileSync("git", ["--no-replace-objects", "-C", directory, ...args]);
  if (fs.realpathSync(git("rev-parse", "--show-toplevel").toString("utf8").trim()) !== directory ||
    git("rev-parse", "HEAD").toString("ascii").trim() !== input.revision)
    throw new Error(`Rust facts checkout differs from metadata for ${input.package}`);
  const tree = git("ls-tree", "-z", input.revision, "--", input.source).toString("utf8");
  const entry = /^100(?:644|755) blob [a-f0-9]{40,64}\t([^\0]+)\0$/u.exec(tree);
  if (entry?.[1] !== input.source)
    throw new Error(`Rust facts Git source is not a regular blob: ${input.package}/${input.source}`);
  const file = canonicalRegularFile(path.join(directory, ...parts), "Rust facts dependency source");
  const bytes = git("show", `${input.revision}:${input.source}`);
  if (!bytes.equals(fs.readFileSync(file)))
    throw new Error(`Rust facts dependency source differs from Git: ${input.package}/${input.source}`);
  return bytes;
}

export function stageRustFactsGitInputs(
  ownerRoot: string,
  metadata: unknown,
  inputs: readonly RustFactsGitInput[],
): RustFactsInputPin[] {
  canonicalDirectory(ownerRoot);
  const { packages } = metadataSchema.parse(metadata);
  if (new Set(inputs.map((input) => input.logical)).size !== inputs.length)
    throw new Error("Rust facts logical dependency inputs are duplicated");

  return inputs.map((input) => {
    if (!/^[a-z0-9][a-z0-9-]*$/u.test(input.package) || !/^[a-f0-9]{40}$/u.test(input.revision))
      throw new Error("Rust facts package or Git revision is invalid");
    const parts = sourceParts(input.source);
    const bytes = pinnedSource(packages, input, parts);
    const digest = sha256(bytes);
    const directories = ["target", "rust-facts-git", input.package, input.revision, ...parts.slice(0, -1)];
    const directory = ensureDirectories(ownerRoot, directories);
    const name = path.basename(input.source);
    const relative = [...directories, name].join("/");
    const file = path.join(directory, name);
    try {
      fs.writeFileSync(file, bytes, { flag: "wx" });
    } catch (error) {
      if (!(error instanceof Error) || !("code" in error) || error.code !== "EEXIST") throw error;
    }
    canonicalRegularFile(file, "Rust facts source snapshot");
    if (!bytes.equals(fs.readFileSync(file)))
      throw new Error(`Rust facts source snapshot differs: ${relative}`);
    return { logical: input.logical, path: relative, sha256: digest };
  });
}
