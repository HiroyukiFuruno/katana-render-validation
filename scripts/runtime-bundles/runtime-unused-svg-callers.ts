import { createHash } from "node:crypto";
import { parseSync } from "@swc/core";
import { z } from "zod";
import {
  astObject,
  browserAstNodes,
  compilerExpression,
  nodeFunctionSpan,
  pageIdentifier,
} from "./runtime-unused-ast";
import type { RawUnusedSource } from "./runtime-unused-diagnostics";
import {
  forbiddenPageBinding,
  importedPageHandle,
  validatePageReceiver,
} from "./runtime-unused-page";
import { type SharedSvgPhysicalSource, sharedSvgCaptureRoute } from "./runtime-unused-svg-sources";

function sharedSvgImport(nodes: ReturnType<typeof browserAstNodes>) {
  const imports = nodes.filter(
    ({ node }) =>
      node.type === "ImportDeclaration" &&
      astObject.parse(node.source).value === "./raster-capture-observation" &&
      node.typeOnly !== true,
  );
  const bindings = imports.flatMap(({ node }) =>
    z
      .array(astObject)
      .parse(node.specifiers)
      .filter(
        (specifier) =>
          specifier.type === "ImportSpecifier" &&
          specifier.isTypeOnly !== true &&
          astObject.parse(specifier.imported ?? specifier.local).value === "resizeSvgCapture",
      )
      .map((specifier) => pageIdentifier.parse(specifier.local)),
  );
  if (bindings.length !== 1 || !bindings[0]) throw new Error("unknown shared SVG import binding");
  return bindings[0];
}

function sharedSvgCaller(
  source: SharedSvgPhysicalSource,
  mode: "officialFallback" | "strictViewBox",
) {
  const module = parseSync(source.code, { syntax: "typescript" });
  const nodes = browserAstNodes(module),
    imported = sharedSvgImport(nodes);
  if (forbiddenPageBinding(astObject.parse(module), imported))
    throw new Error("shared SVG import shadow/reassignment");
  const calls = nodes.filter(
    ({ node }) =>
      node.type === "CallExpression" &&
      astObject.parse(node.callee).type === "Identifier" &&
      astObject.parse(node.callee).value === imported.value &&
      astObject.parse(node.callee).ctxt === imported.ctxt,
  );
  const selected = calls[0];
  if (
    calls.length !== 1 ||
    !selected ||
    selected.method !== (mode === "officialFallback" ? "resizeCapture" : "capture")
  )
    throw new Error("unknown shared SVG caller/facade");
  const args = z
    .array(z.object({ spread: z.null(), expression: astObject }))
    .parse(selected.node.arguments);
  if (
    args.length !== 3 ||
    !args[0] ||
    !args[1] ||
    !args[2] ||
    args[2].expression.type !== "StringLiteral" ||
    args[2].expression.value !== mode
  )
    throw new Error("changed shared SVG caller mode");
  validatePageReceiver(importedPageHandle(nodes), { object: args[0].expression }, selected.owner);
  const range = nodeFunctionSpan(source.code, module.span.start, selected.node.span);
  const strictRange = nodeFunctionSpan(source.code, module.span.start, args[1].expression.span);
  const strictSource = source.code.slice(strictRange.start, strictRange.end);
  if (
    compilerExpression(`(${strictSource});`) !==
    compilerExpression(
      mode === "officialFallback"
        ? "(strict);"
        : '(this.options.referenceMode === "strictVendorOriginal");',
    )
  )
    throw new Error("changed shared SVG strict argument");
  return {
    sourcePath: source.sourcePath,
    sourceSha256: source.sha256,
    ...range,
    mode,
    strictSource,
    callAstSha256: createHash("sha256")
      .update(compilerExpression(`(${source.code.slice(range.start, range.end)});`))
      .digest("hex"),
  };
}

export function inspectSharedSvgCaptureCallers(official: RawUnusedSource, raster: RawUnusedSource) {
  const [officialBinding, rasterBinding] = sharedSvgCaptureRoute;
  if (!officialBinding || !rasterBinding) throw new Error("missing shared SVG caller route");
  return [
    sharedSvgCaller(
      {
        sourcePath: officialBinding.sourcePath,
        sourceSha256: officialBinding.sourceSha256,
        code: official.code,
        sha256: official.sha256,
      },
      "officialFallback",
    ),
    sharedSvgCaller(
      {
        sourcePath: rasterBinding.sourcePath,
        sourceSha256: rasterBinding.sourceSha256,
        code: raster.code,
        sha256: raster.sha256,
      },
      "strictViewBox",
    ),
  ];
}
