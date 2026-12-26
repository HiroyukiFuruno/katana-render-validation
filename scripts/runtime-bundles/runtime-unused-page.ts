import { parseSync } from "@swc/core";
import MagicString from "magic-string";
import { z } from "zod";
import {
  astObject,
  astSpan,
  browserAstNodes,
  compilerExpression,
  pageIdentifier,
} from "./runtime-unused-ast";
import { pagePickCaptureViewportType, pagePickEvaluateType } from "./runtime-unused-page-types";

export function callbackTypeRemovals(
  callback: Record<string, unknown>,
  offset: (at: number) => number,
) {
  const ranges = browserAstNodes(callback)
    .flatMap(({ node: type }) => {
      if (type.type === "TsTypeAnnotation" || type.type === "TsTypeParameterInstantiation") {
        const range = astSpan.parse(type.span);
        return [{ start: offset(range.start), end: offset(range.end) }];
      }
      if (type.type === "TsAsExpression") {
        const expression = astObject.parse(type.expression);
        return [
          {
            start: offset(astSpan.parse(expression.span).end),
            end: offset(astSpan.parse(type.span).end),
          },
        ];
      }
      return [];
    })
    .sort((a, b) => a.start - b.start || b.end - a.end);
  return removeNestedCallbackTypeRanges(ranges);
}
function removeNestedCallbackTypeRanges(
  ranges: readonly { start: number; end: number }[],
): { start: number; end: number }[] {
  return ranges.filter(
    (range, index) =>
      !ranges.some(
        (outer, outerIndex) =>
          index !== outerIndex &&
          outer.start <= range.start &&
          outer.end >= range.end &&
          (outer.start < range.start || outer.end > range.end),
      ),
  );
}
export function eraseCallbackTypes(
  code: string,
  start: number,
  end: number,
  removals: readonly { start: number; end: number }[],
) {
  const emitted = new MagicString(code);
  emitted.remove(0, start).remove(end, code.length);
  let previous = start;
  for (const range of removals) {
    if (range.start < previous || range.end > end)
      throw new Error("overlapping/unknown callback type erasure");
    emitted.remove(range.start, range.end);
    previous = range.end;
  }
  if (
    compilerExpression(`(${code.slice(start, end)});`) !==
    compilerExpression(`(${emitted.toString()});`)
  )
    throw new Error("callback runtime AST changed");
  parseSync(`(${emitted.toString()});`, { syntax: "ecmascript" });
  return compilerExpression(`(${emitted.toString()});`);
}

export function importedPageHandle(nodes: readonly { node: Record<string, unknown> }[]) {
  const imports = nodes.filter(({ node }) => node.type === "ImportDeclaration");
  const bindings = imports.flatMap(({ node }) => {
    const source = astObject.parse(node.source);
    if (source.value !== "./official-renderer-types" || node.typeOnly !== true) return [];
    return z
      .array(astObject)
      .parse(node.specifiers)
      .filter((specifier) => {
        if (specifier.type !== "ImportSpecifier") return false;
        const imported = specifier.imported === null ? specifier.local : specifier.imported;
        return astObject.parse(imported).value === "PageHandle";
      })
      .map((specifier) => pageIdentifier.parse(specifier.local));
  });
  if (bindings.length !== 1 || !bindings[0]) throw new Error("unknown PageHandle import binding");
  return bindings[0];
}
function methodPageParameter(owner: Record<string, unknown> | null) {
  if (!owner) throw new Error("page callback outside actual method");
  const fn = owner.type === "ClassMethod" ? astObject.parse(owner.function) : owner;
  const first = z.array(astObject).parse(fn.params)[0];
  if (!first) throw new Error("missing PageHandle method parameter");
  return astObject.parse(first.pat);
}
export function forbiddenPageBinding(
  owner: Record<string, unknown>,
  binding: z.infer<typeof pageIdentifier>,
) {
  return browserAstNodes(owner).some(({ node }) => {
    const targets = pageBindingTargets(node);
    return targets.some((target) =>
      browserAstNodes(target).some(({ node: identifier }) => {
        if (identifier.type !== "Identifier" || identifier.value !== binding.value) return false;
        const span = astSpan.parse(identifier.span);
        return span.start !== binding.span.start || span.end !== binding.span.end;
      }),
    );
  });
}
export function validatePageReceiver(
  imported: z.infer<typeof pageIdentifier>,
  member: Record<string, unknown>,
  owner: Record<string, unknown> | null,
  pickEvaluate: boolean | "captureViewport" = false,
) {
  const parameter = methodPageParameter(owner);
  const binding = pageIdentifier.parse(parameter),
    receiver = pageIdentifier.parse(member.object);
  const annotation = astObject.parse(astObject.parse(parameter.typeAnnotation).typeAnnotation);
  const type =
    pickEvaluate === true
      ? pagePickEvaluateType(annotation)
      : pickEvaluate === "captureViewport"
        ? pagePickCaptureViewportType(annotation)
        : pageIdentifier.parse(annotation.typeName);
  if (
    annotation.type !== "TsTypeReference" ||
    type.value !== imported.value ||
    type.ctxt !== imported.ctxt ||
    parameter.optional === true
  )
    throw new Error("unknown PageHandle parameter type binding");
  if (binding.value !== receiver.value || binding.ctxt !== receiver.ctxt)
    throw new Error("page callback receiver differs from actual parameter");
  if (!owner || forbiddenPageBinding(owner, binding))
    throw new Error("page callback parameter shadow/reassignment");
}

function pageBindingTargets(node: Record<string, unknown>): unknown[] {
  if (node.type === "AssignmentExpression") return [node.left];
  if (node.type === "UpdateExpression") return [node.argument];
  return commonDeclarationTargets(node);
}

export function commonDeclarationTargets(node: Record<string, unknown>): unknown[] {
  switch (node.type) {
    case "VariableDeclarator":
      return [node.id];
    case "Parameter":
      return [node.pat];
    case "CatchClause":
      return [node.param];
    case "ArrowFunctionExpression":
      return z.array(z.unknown()).parse(node.params);
    default:
      return [];
  }
}
