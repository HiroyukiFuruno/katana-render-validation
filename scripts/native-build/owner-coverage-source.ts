import { parseArgs } from "node:util";
import { captureNativeSourceManifest } from "./git-source-manifest";

const { values } = parseArgs({
  args: process.argv.slice(2),
  options: { root: { type: "string" }, "coverage-inputs": { type: "boolean" } },
  strict: true,
});
if (typeof values.root !== "string") throw new Error("Absolute canonical --root is required");

const manifest = captureNativeSourceManifest(values.root);
const result = values["coverage-inputs"]
  ? {
      schema: "krr-native-coverage-source-inputs-v1",
      sourceDigest: manifest.digest,
      coverageInputDigest: manifest.digest,
    }
  : manifest;
process.stdout.write(`${JSON.stringify(result)}\n`);
