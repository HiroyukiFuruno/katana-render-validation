import { createHash } from "node:crypto";
import { parseSync, transformSync } from "@swc/core";
import { z } from "zod";
import { astObject, browserAstNodes, nodeFunctionSpan, pageIdentifier } from "./runtime-unused-ast";
import {
  callbackTypeRemovals,
  eraseCallbackTypes,
  forbiddenPageBinding,
  importedPageHandle,
  validatePageReceiver,
} from "./runtime-unused-page";
import {
  sharedSvgCallbackHasClosedGlobals,
  sharedSvgCaptureDataBinding,
} from "./runtime-unused-svg-bindings";

function sharedSvgFunction(code: string) {
  const module = parseSync(code, { syntax: "typescript" });
  const exports = module.body.filter(
    (node) =>
      node.type === "ExportDeclaration" &&
      node.declaration.type === "FunctionDeclaration" &&
      node.declaration.identifier?.value === "resizeSvgCapture",
  );
  const selected = exports[0];
  if (
    exports.length !== 1 ||
    !selected ||
    selected.type !== "ExportDeclaration" ||
    selected.declaration.type !== "FunctionDeclaration"
  )
    throw new Error("unknown shared SVG function export");
  const owner = astObject.parse(selected.declaration);
  const nodes = browserAstNodes(owner, "resizeSvgCapture", owner);
  const members = nodes.filter(
    ({ node }) =>
      node.type === "MemberExpression" &&
      astObject.parse(node.object).type === "Identifier" &&
      astObject.parse(node.object).value === "page" &&
      astObject.parse(node.property).value === "evaluate",
  );
  const member = members[0]?.node;
  if (members.length !== 1 || !member) throw new Error("unknown shared SVG evaluate site");
  validatePageReceiver(importedPageHandle(browserAstNodes(module)), member, owner, true);
  const call = nodes.find(
    ({ node }) =>
      node.type === "CallExpression" && JSON.stringify(node.callee) === JSON.stringify(member),
  )?.node;
  if (!call) throw new Error("escaped shared SVG evaluate call");
  return { module, owner, call };
}

export function inspectSharedSvgCaptureCallback(code: string) {
  const { module, owner, call } = sharedSvgFunction(code);
  const args = z.array(z.object({ spread: z.null(), expression: astObject })).parse(call.arguments);
  const callback = args[0]?.expression;
  const data = args[1]?.expression;
  if (args.length !== 2 || callback?.type !== "Identifier" || data?.type !== "ObjectExpression")
    throw new Error("unknown shared SVG callback/data");
  const selected = sharedSvgCaptureFunction(module, callback, owner);
  sharedSvgCaptureDataBinding(owner, selected, data);
  const span = (value: unknown) => nodeFunctionSpan(code, module.span.start, value);
  const range = span(selected.span),
    dataRange = span(data.span);
  const removals = callbackTypeRemovals(selected, (at) => span({ start: at, end: at }).start);
  const runtimeAst = eraseCallbackTypes(code, range.start, range.end, removals);
  const compiled = transformSync(`(${code.slice(range.start, range.end)});`, {
    jsc: { parser: { syntax: "typescript" }, target: "es2022" },
  }).code;
  if (!sharedSvgCallbackHasClosedGlobals(compiled))
    throw new Error("shared SVG callback has free host closure");
  return {
    ...range,
    removals,
    data: code.slice(dataRange.start, dataRange.end),
    runtimeAstSha256: createHash("sha256").update(runtimeAst).digest("hex"),
    callAstSha256: createHash("sha256").update(JSON.stringify(call)).digest("hex"),
  };
}

function sharedSvgCaptureFunction(
  module: unknown,
  callback: Record<string, unknown>,
  owner: Record<string, unknown>,
) {
  const reference = pageIdentifier.parse(callback),
    declarations = sharedSvgFunctionDeclarations(module),
    matches = declarations.filter(
      ({ declaration }) => astObject.parse(declaration.identifier).value === "sizeSvgCapture",
    ),
    selected = matches[0];
  if (
    reference.value !== "sizeSvgCapture" ||
    matches.length !== 1 ||
    !selected ||
    !selected.local ||
    astObject.parse(selected.declaration.identifier).ctxt !== reference.ctxt ||
    forbiddenPageBinding(owner, reference)
  )
    throw new Error("unknown/shared SVG callback binding");
  return selected.declaration;
}

function sharedSvgFunctionDeclarations(module: unknown) {
  return z
    .array(astObject)
    .parse(astObject.parse(module).body)
    .flatMap((statement) => {
      if (statement.type === "FunctionDeclaration")
        return [{ declaration: statement, local: true }];
      if (statement.type !== "ExportDeclaration") return [];
      const declaration = astObject.parse(statement.declaration);
      return declaration.type === "FunctionDeclaration" ? [{ declaration, local: false }] : [];
    });
}
