import { parseSync } from "@swc/core";
import { z } from "zod";
import { astObject, browserAstNodes, pageIdentifier } from "./runtime-unused-ast";
import { commonDeclarationTargets } from "./runtime-unused-page";

export function sharedSvgCaptureDataBinding(
  owner: Record<string, unknown>,
  callback: Record<string, unknown>,
  data: Record<string, unknown>,
) {
  const properties = z.array(astObject).parse(data.properties);
  if (
    !sharedSvgCaptureDataMatchesOwner(owner, properties) ||
    !sharedSvgCapturePatternMatches(callback)
  )
    throw new Error("changed shared SVG serialized parameter binding");
}

function sharedSvgCaptureDataMatchesOwner(
  owner: Record<string, unknown>,
  properties: Record<string, unknown>[],
) {
  const outerNames = z
    .array(astObject)
    .parse(owner.params)
    .slice(1)
    .map((parameter) => pageIdentifier.parse(parameter.pat));
  const identifiers = properties.slice(0, 2).map((property) => pageIdentifier.parse(property));
  const rawSvg = properties[2] ? astObject.parse(properties[2]) : undefined;
  if (
    properties.length !== 3 ||
    outerNames.map(({ value }) => value).join("/") !== "strict/mode" ||
    identifiers.map(({ value }) => value).join("/") !== "strict/mode" ||
    identifiers.some((property, index) => property.ctxt !== outerNames[index]?.ctxt) ||
    !rawSvg ||
    rawSvg.type !== "KeyValueProperty" ||
    astObject.parse(rawSvg.key).type !== "Identifier" ||
    astObject.parse(rawSvg.key).value !== "rawSvg" ||
    astObject.parse(rawSvg.value).type !== "NullLiteral"
  )
    return false;
  return true;
}

function sharedSvgCapturePatternMatches(callback: Record<string, unknown>): boolean {
  const params = z.array(astObject).parse(callback.params);
  if (params.length !== 1) return false;
  const pattern = astObject.parse(params[0]?.pat),
    properties = z.array(astObject).parse(pattern.properties);
  return (
    pattern.type === "ObjectPattern" &&
    properties.length === 3 &&
    properties.every(
      (property) => property.type === "AssignmentPatternProperty" && property.value === null,
    ) &&
    properties.map((property) => pageIdentifier.parse(property.key).value).join("/") ===
      "strict/mode/rawSvg"
  );
}

export function sharedSvgCallbackHasClosedGlobals(compiled: string): boolean {
  const ast = parseSync(compiled, { syntax: "ecmascript" }),
    nodes = browserAstNodes(ast),
    bindings = sharedSvgCallbackBindingContexts(nodes);
  return nodes.every(({ node }) => sharedSvgIdentifierIsBound(node, bindings));
}

function sharedSvgCallbackBindingContexts(nodes: ReturnType<typeof browserAstNodes>): Set<number> {
  const bindings = new Set<number>();
  for (const { node } of nodes) {
    for (const target of sharedSvgDeclarationTargets(node))
      for (const { node: identifier } of browserAstNodes(target))
        if (identifier.type === "Identifier" && typeof identifier.ctxt === "number")
          bindings.add(identifier.ctxt);
  }
  return bindings;
}

function sharedSvgDeclarationTargets(node: Record<string, unknown>): unknown[] {
  if (node.type === "FunctionDeclaration" || node.type === "FunctionExpression")
    return [node.identifier];
  return commonDeclarationTargets(node);
}

function sharedSvgIdentifierIsBound(node: Record<string, unknown>, bindings: Set<number>): boolean {
  if (node.type !== "Identifier" || typeof node.ctxt !== "number" || node.ctxt === 0) return true;
  if (bindings.has(node.ctxt)) return true;
  return (
    node.ctxt === 1 &&
    [
      "Array",
      "DOMParser",
      "Error",
      "Math",
      "Node",
      "Number",
      "String",
      "document",
      "undefined",
    ].includes(String(node.value))
  );
}
