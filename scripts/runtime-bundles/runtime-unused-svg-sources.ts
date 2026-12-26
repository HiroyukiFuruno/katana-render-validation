import { createHash } from "node:crypto";
import { parseSync } from "@swc/core";
import { z } from "zod";
import { astObject, browserAstNodes } from "./runtime-unused-ast";
import { physicalUnusedSource, type RawUnusedSource } from "./runtime-unused-diagnostics";

export const sharedSvgCaptureRoute = [
  {
    sourcePath: "scripts/mermaid/official-renderer.ts",
    sourceSha256: "8501901466eb29ce55f25c5642714723e7390d139802bea1b9cb9c75f46b91fa",
  },
  {
    sourcePath: "scripts/mermaid/rasterize-svg-dir.ts",
    sourceSha256: "bf088033942817d097fb2ef957c6c62634f179aebf474c86536321d8687fce3e",
  },
  {
    sourcePath: "scripts/mermaid/raster-capture-observation.ts",
    sourceSha256: "556e9b28c2afe6e440e00f64cc6b10f6959f1c7768e99d1a731a728d1001c723",
  },
  {
    sourcePath: "scripts/mermaid/official-renderer-types.ts",
    sourceSha256: "7c79bb7f95bfdf504d9095378fb2cf53ae1ac23f7bdb5ec902de230546edc9c3",
  },
] as const;

const sharedSvgSelectedNodeSha256 = {
  baseHtml: "9d13c143a282d73441506a59807c9d486957ff64a4d42816581c3c914a619750",
  rasterCaptureHtml: "b1f95211bdab98685fe00dc49eb2082282b180ef9d0aac19f0117b06c9e1bc1e",
} as const;
const sharedSvgTypeNodeSha256 = {
  BrowserLauncher: "917e723ef0f3bd4e2c000abec9a0480fe31fff40f3c8181c57c55351c1a94142",
  PlaywrightModule: "1174ef035b916fd60bbb72203df912cdaf3b927bde8c25ee921794a4ee112897",
  BrowserIdentityCDPSession: "3775ad04597e9aeeb8ef951210ffa61f63c5b98be355b4d0de2b363eaaf6f401",
  BrowserHandle: "a14f95523dc02dfd153afb297a83d79a889dcc34c51a0fe896447ccbbf8ea67b",
  PageHandle: "403345ef295e9a4869df2cafc3ed7061fe1951153ce5f9e14e29fdf259f1cf58",
  LocatorHandle: "4e643e91e1c0b876d67f12813c02dc1bd4f66cf810a2a3142309eca9edd6c756",
} as const;

function sharedSvgSemanticSha256(node: Record<string, unknown>) {
  return createHash("sha256")
    .update(
      JSON.stringify(node, (key, value: unknown) =>
        ["span", "ctxt", "raw"].includes(key)
          ? undefined
          : key === "spread" && value !== null
            ? true
            : value,
      ),
    )
    .digest("hex");
}

function verifySharedSvgSelectedNodes(raster: string, types: string) {
  const rasterModule = parseSync(raster, { syntax: "typescript" });
  const rasterDeclarations = rasterModule.body
    .filter((statement) => statement.type === "ExportDeclaration")
    .map((statement) => astObject.parse(statement.declaration));
  const rasterizer = rasterDeclarations.filter(
    (declaration) =>
      declaration.type === "ClassDeclaration" &&
      astObject.parse(declaration.identifier).value === "SvgBrowserRasterizer",
  );
  const baseHtml = rasterizer.flatMap((declaration) =>
    z
      .array(astObject)
      .parse(declaration.body)
      .filter(
        (member) =>
          member.type === "ClassMethod" && astObject.parse(member.key).value === "baseHtml",
      ),
  );
  const captureHtml = rasterDeclarations.filter(
    (declaration) =>
      declaration.type === "FunctionDeclaration" &&
      astObject.parse(declaration.identifier).value === "rasterCaptureHtml",
  );
  if (
    rasterizer.length !== 1 ||
    baseHtml.length !== 1 ||
    captureHtml.length !== 1 ||
    !baseHtml[0] ||
    !captureHtml[0] ||
    sharedSvgSemanticSha256(baseHtml[0]) !== sharedSvgSelectedNodeSha256.baseHtml ||
    sharedSvgSemanticSha256(captureHtml[0]) !== sharedSvgSelectedNodeSha256.rasterCaptureHtml
  )
    throw new Error("changed shared SVG raster HTML source nodes");

  const typeNodes = browserAstNodes(parseSync(types, { syntax: "typescript" }));
  for (const [name, sha256] of Object.entries(sharedSvgTypeNodeSha256)) {
    const selected = typeNodes.filter(
      ({ node }) =>
        node.type === "TsInterfaceDeclaration" && astObject.parse(node.id).value === name,
    );
    if (
      selected.length !== 1 ||
      !selected[0] ||
      sharedSvgSemanticSha256(selected[0].node) !== sha256
    )
      throw new Error(`changed shared SVG renderer ABI: ${name}`);
  }
}

export function sharedSvgLiveRoute(sources: readonly SharedSvgPhysicalSource[]) {
  return sources.map(({ sourcePath, sha256 }) => ({ sourcePath, sourceSha256: sha256 }));
}

export type SharedSvgPhysicalSource = {
  sourcePath: string;
  sourceSha256: string;
  code: string;
  sha256: string;
};

export function sharedSvgPhysicalSources(
  raw: ReadonlyMap<string, RawUnusedSource>,
): SharedSvgPhysicalSource[] {
  const sources = sharedSvgCaptureRoute.map((binding, index) => {
    const source = raw.get(binding.sourcePath);
    if (
      !source ||
      (index !== 1 && index !== 3 && source.sha256 !== binding.sourceSha256) ||
      physicalUnusedSource(Buffer.from(source.code)).sha256 !== source.sha256
    )
      throw new Error(`changed/missing shared SVG consumer: ${binding.sourcePath}`);
    return {
      sourcePath: binding.sourcePath,
      sourceSha256: source.sha256,
      code: source.code,
      sha256: source.sha256,
    };
  });
  const raster = sources[1],
    types = sources[3];
  if (!raster || !types) throw new Error("missing shared SVG selected consumers");
  verifySharedSvgSelectedNodes(raster.code, types.code);
  return sources;
}
