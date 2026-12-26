import { parseSync } from "@swc/core";
import { z } from "zod";
import {
  astObject,
  browserAstNodes,
  compilerExpression,
  nodeFunctionSpan,
} from "./runtime-unused-ast";
import type { RawUnusedSource } from "./runtime-unused-diagnostics";

export const sequenceVmPaths = [
  "crates/katana-render-runtime/src/markdown/mermaid_renderer/js_runtime/svg_sequence_activation_fixes.js",
  "scripts/mermaid/svg_sequence_activation_fixes_test.ts",
] as const;
const sequenceVmSymbol = "katanaNormalizeSequenceActivationSvg";
const sequenceVmLoaded = `readFileSync(new URL("../../${sequenceVmPaths[0]}", import.meta.url), "utf8")`;
const sequenceVmNormalize = `function normalize(svg: string): string {
  const context = createContext({});
  runInContext(SEQUENCE_FIXES, context);
  return (runInContext("${sequenceVmSymbol}", context) as SvgNormalizer)(svg);
}`;

function verifySequenceVmImports(module: ReturnType<typeof parseSync>) {
  const imports = module.body.filter((statement) => statement.type === "ImportDeclaration");
  const names = [
    ["expect", "test"],
    ["createHash"],
    ["readFileSync"],
    ["createContext", "runInContext"],
  ];
  if (
    imports.length !== names.length ||
    imports.some(
      (statement, index) =>
        (index < 2 && statement.source.value !== ["bun:test", "node:crypto"][index]) ||
        statement.typeOnly ||
        statement.specifiers
          .map((specifier) =>
            specifier.type === "ImportSpecifier" && !specifier.isTypeOnly
              ? specifier.local.value
              : "",
          )
          .join("/") !== names[index]?.join("/"),
    )
  )
    throw new Error("unknown sequence VM import/SDK namespace shape");
  if (
    browserAstNodes(module).some(
      ({ node }) =>
        node.type === "CallExpression" &&
        (astObject.parse(node.callee).type === "Import" ||
          astObject.parse(node.callee).value === "require" ||
          (astObject.parse(node.callee).type === "MemberExpression" &&
            astObject.parse(astObject.parse(node.callee).property).value === "getBuiltinModule")),
    )
  )
    throw new Error("unknown sequence VM dynamic SDK loader");
}

export function inspectSequenceVmOwner(raw: ReadonlyMap<string, RawUnusedSource>) {
  const source = raw.get(sequenceVmPaths[0]),
    caller = raw.get(sequenceVmPaths[1]);
  if (!source || !caller) throw new Error("missing sequence VM physical source");
  const module = parseSync(caller.code, { syntax: "typescript" });
  verifySequenceVmImports(module);
  const nodes = browserAstNodes(module);
  const span = (node: Record<string, unknown>) => nodeFunctionSpan(caller.code, 1, node.span);
  const selected = nodes.filter(
    ({ node }) =>
      node.type === "FunctionDeclaration" && astObject.parse(node.identifier).value === "normalize",
  );
  if (selected.length !== 1 || !selected[0])
    throw new Error("missing/ambiguous sequence VM consumer");
  const callerRange = span(selected[0].node);
  if (
    compilerExpression(caller.code.slice(callerRange.start, callerRange.end)) !==
    compilerExpression(sequenceVmNormalize)
  )
    throw new Error("changed sequence VM load/context/result call");
  const loaded = module.body
    .flatMap((statement) =>
      statement.type === "VariableDeclaration" && statement.kind === "const"
        ? statement.declarations
        : [],
    )
    .filter(
      (declaration) =>
        declaration.id.type === "Identifier" && declaration.id.value === "SEQUENCE_FIXES",
    );
  const binding = loaded[0];
  if (
    loaded.length !== 1 ||
    !binding?.init ||
    compilerExpression(
      caller.code.slice(
        span(astObject.parse(binding.init)).start,
        span(astObject.parse(binding.init)).end,
      ),
    ) !== compilerExpression(sequenceVmLoaded)
  )
    throw new Error("changed sequence VM loaded JS path/encoding");
  const calls = browserAstNodes(selected[0].node).filter(
    ({ node }) => node.type === "CallExpression",
  );
  const callee = (name: string) =>
    calls.filter(({ node }) => astObject.parse(node.callee).value === name);
  const contexts = callee("createContext"),
    runs = callee("runInContext");
  if (contexts.length !== 1 || runs.length !== 2 || !contexts[0] || !runs[0] || !runs[1])
    throw new Error("changed sequence VM call inventory");
  const args = (node: Record<string, unknown>) =>
    z
      .array(astObject)
      .parse(node.arguments)
      .map((arg) => astObject.parse(arg.expression));
  const loadArgs = args(runs[0].node),
    lookupArgs = args(runs[1].node);
  const literal = lookupArgs[0];
  if (literal?.type !== "StringLiteral" || literal.value !== sequenceVmSymbol)
    throw new Error("changed sequence VM lookup literal");
  const literalSpan = span(literal);
  if (caller.code.slice(literalSpan.start, literalSpan.end) !== JSON.stringify(sequenceVmSymbol))
    throw new Error("escaped sequence VM lookup literal");
  const readCall = astObject.parse(binding.init);
  const at = (node: unknown) => span(astObject.parse(node)).start;
  return {
    pins: sequenceVmPaths.map((sourcePath) => ({
      sourcePath,
      sourceSha256: raw.get(sourcePath)?.sha256 ?? "",
    })),
    sourceBindingStart: at(binding.id),
    readFileStart: at(readCall.callee),
    urlConstructorStart: at(astObject.parse(args(readCall)[0]).callee),
    createContextStart: at(contexts[0].node.callee),
    loadCalleeStart: at(runs[0].node.callee),
    lookupCalleeStart: at(runs[1].node.callee),
    loadSourceStart: at(loadArgs[0]),
    loadContextStart: at(loadArgs[1]),
    lookupContextStart: at(lookupArgs[1]),
    literalSpan,
    callerRange,
  };
}
