import { parseSync } from "@swc/core";
import { z } from "zod";
import {
  astObject,
  astSpan,
  browserAstNodes,
  nodeFunctionSpan,
  pageIdentifier,
} from "./runtime-unused-ast";

const nodeFunctionBase = "crates/katana-render-runtime/src/renderer/backends/html_runtime/";
export const nodeFunctionRoute = [
  {
    sourcePath: `${nodeFunctionBase}dom_bootstrap_test.js`,
  },
  {
    sourcePath: `${nodeFunctionBase}dom_bootstrap.js`,
  },
] as const;
export const nodeFunctionSelectedSpanSha256 = [
  "0ccea4f540973429a27ef926369005d82b90c288e3d920fb4d0e899e61416ee4",
  "e2d2c18a1a0a1197aa55fab3856b59ed1dfe0b5115efdcaa4c546bab8ec0dd33",
  "79067331066423188375ae973f6367a855a0e9d041a6d975f5c0f287b53833f8",
] as const;
export const nodeFunctionParameters = [
  "globalThis",
  "window",
  "document",
  "__krrLifecyclePropertyOverrides",
  "__krrStoreEventHandler",
];
export const nodeFunctionReturn = "return globalThis.__krrInstallStaticBodyLoadHandler;";
export const nodeFunctionRegex = [
  /^const __krrInstallBodyLoadHandler = \(body, source\) => \{[\s\S]*?^\};/m,
  /^globalThis\.__krrInstallStaticBodyLoadHandler = \(parserSource, laterToken = false\) => \{[\s\S]*?^\};/m,
];

function nodeFunctionDeclarations(code: string) {
  const module = parseSync(code, { syntax: "ecmascript" });
  const declarations = module.body.flatMap((statement) =>
    statement.type === "VariableDeclaration" && statement.kind === "const"
      ? statement.declarations
      : [],
  );
  const find = (name: string) => {
    const found = declarations.filter(
      (declaration) => declaration.id.type === "Identifier" && declaration.id.value === name,
    );
    if (found.length !== 1 || !found[0]?.init)
      throw new Error("missing/ambiguous node Function binding");
    return found[0].init;
  };
  return { module, find };
}

function nodeFunctionStringParameters(
  arguments_: readonly { expression: Record<string, unknown> }[],
  code: string,
  moduleStart: number,
) {
  const strings = arguments_
    .slice(0, -1)
    .map(({ expression }) =>
      z
        .object({ type: z.literal("StringLiteral"), value: z.string(), span: astSpan })
        .parse(expression),
    );
  if (
    strings.some((argument) => {
      const range = nodeFunctionSpan(code, moduleStart, argument.span);
      return code.slice(range.start, range.end) !== JSON.stringify(argument.value);
    }) ||
    JSON.stringify(strings.map((argument) => argument.value)) !==
      JSON.stringify(nodeFunctionParameters)
  )
    throw new Error("changed node Function parameters");
  return strings;
}

function nodeFunctionBodyTemplate(arguments_: readonly { expression: Record<string, unknown> }[]) {
  const template = z
    .object({
      type: z.literal("TemplateLiteral"),
      expressions: z.array(pageIdentifier),
      quasis: z.array(z.object({ cooked: z.string(), raw: z.string(), span: astSpan })),
    })
    .parse(arguments_.at(-1)?.expression);
  if (
    template.expressions.map((expression) => expression.value).join("/") !==
      "bodyLoadHandler/staticBodyLoadHandler" ||
    template.quasis.map((quasi) => quasi.cooked).join("|") !== `|\n|\n${nodeFunctionReturn}`
  )
    throw new Error("changed node Function body/return");
  return template;
}

export function nodeFunctionConstructor(code: string) {
  const { module, find } = nodeFunctionDeclarations(code);
  const caller = find("installStaticLoadHandler");
  if (
    caller.type !== "ArrowFunctionExpression" ||
    astObject.parse(caller.body).type !== "FunctionBody"
  )
    throw new Error("unknown node Function caller");
  const constructors = browserAstNodes(caller).filter(
    ({ node }) =>
      node.type === "NewExpression" && astObject.parse(node.callee).value === "Function",
  );
  if (constructors.length !== 1) throw new Error("missing/ambiguous node Function constructor");
  const construction = constructors[0]?.node;
  if (!construction) throw new Error("missing node Function constructor");
  const arguments_ = z
    .array(z.object({ spread: z.null(), expression: astObject }))
    .parse(construction.arguments);
  const strings = nodeFunctionStringParameters(arguments_, code, module.span.start);
  const template = nodeFunctionBodyTemplate(arguments_);
  const span = (value: unknown) => nodeFunctionSpan(code, module.span.start, value);
  return { find, caller, strings, template, span };
}
