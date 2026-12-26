import { createHash } from "node:crypto";
import { parseSync } from "@swc/core";
import { browserAstNodes, compilerExpression } from "./runtime-unused-ast";
import type { BrowserUnusedProgram } from "./runtime-unused-browser-program";
import { physicalUnusedSource, type RawUnusedSource } from "./runtime-unused-diagnostics";
import {
  nodeFunctionConstructor,
  nodeFunctionRegex,
  nodeFunctionReturn,
  nodeFunctionRoute,
  nodeFunctionSelectedSpanSha256,
} from "./runtime-unused-node-builder";

function nodeFunctionBodyPrograms(
  resource: RawUnusedSource,
  inspected: ReturnType<typeof nodeFunctionConstructor>,
  consumerRoute: readonly { sourcePath: string; sourceSha256: string }[],
) {
  return nodeFunctionRegex.map((regex, index): BrowserUnusedProgram => {
    const selection = inspected.find(index === 0 ? "bodyLoadHandler" : "staticBodyLoadHandler");
    const literals = browserAstNodes(selection).filter(({ node }) => node.type === "RegExpLiteral");
    if (
      literals.length !== 1 ||
      literals[0]?.node.pattern !== regex.source ||
      literals[0]?.node.flags !== regex.flags
    )
      throw new Error("changed node Function regex selector");
    const match = regex.exec(resource.code);
    if (!match || resource.code.slice(match.index + match[0].length).match(regex))
      throw new Error("missing/ambiguous node Function body resource");
    if (
      createHash("sha256").update(match[0]).digest("hex") !==
      nodeFunctionSelectedSpanSha256[index + 1]
    )
      throw new Error("changed node Function selected resource body");
    parseSync(match[0], { syntax: "ecmascript" });
    return {
      sourcePath: nodeFunctionRoute[1].sourcePath,
      sourceSha256: resource.sha256,
      mode: "node-function-test",
      role: "node-function-body",
      start: match.index,
      end: match.index + match[0].length,
      removals: [],
      data: null,
      consumerRoute,
    };
  });
}

function verifyNodeFunctionBinding(producer: RawUnusedSource, resource: RawUnusedSource) {
  if (
    physicalUnusedSource(Buffer.from(producer.code)).sha256 !== producer.sha256 ||
    physicalUnusedSource(Buffer.from(resource.code)).sha256 !== resource.sha256
  )
    throw new Error("changed node Function consumer/resource");
}

function nodeFunctionLiveRoute(producer: RawUnusedSource, resource: RawUnusedSource) {
  return [
    { sourcePath: nodeFunctionRoute[0].sourcePath, sourceSha256: producer.sha256 },
    { sourcePath: nodeFunctionRoute[1].sourcePath, sourceSha256: resource.sha256 },
  ];
}

export function inspectNodeFunctionPrograms(
  producer: RawUnusedSource,
  resource: RawUnusedSource,
): BrowserUnusedProgram[] {
  verifyNodeFunctionBinding(producer, resource);
  const inspected = nodeFunctionConstructor(producer.code);
  const consumerRoute = nodeFunctionLiveRoute(producer, resource);
  const callerRange = inspected.span(inspected.caller.span);
  if (
    createHash("sha256")
      .update(producer.code.slice(callerRange.start, callerRange.end))
      .digest("hex") !== nodeFunctionSelectedSpanSha256[0]
  )
    throw new Error("changed node Function selected caller");
  const ranges = inspected.strings.map((argument) => inspected.span(argument.span));
  const first = ranges[0],
    last = ranges.at(-1),
    tail = inspected.template.quasis.at(-1);
  if (!first || !last || !tail || tail.raw !== `\\n${nodeFunctionReturn}`)
    throw new Error("unknown node Function source ranges");
  const callerSourceRange = {
    sourcePath: nodeFunctionRoute[0].sourcePath,
    sourceSha256: producer.sha256,
    ...callerRange,
  };
  const callAstSha256 = createHash("sha256")
    .update(compilerExpression(producer.code.slice(callerRange.start, callerRange.end)))
    .digest("hex");
  const common = {
    callerRange: callerSourceRange,
    callAstSha256,
    sourcePath: nodeFunctionRoute[0].sourcePath,
    sourceSha256: producer.sha256,
    mode: "node-function-test" as const,
    data: null,
    consumerRoute,
  };
  return nodeFunctionSelectedPrograms(resource, inspected, ranges, first, last, tail, common);
}

function nodeFunctionSelectedPrograms(
  resource: RawUnusedSource,
  inspected: ReturnType<typeof nodeFunctionConstructor>,
  ranges: readonly { start: number; end: number }[],
  first: { start: number; end: number },
  last: { start: number; end: number },
  tail: { span: unknown },
  common: Omit<BrowserUnusedProgram, "role" | "start" | "end" | "removals"> &
    Required<Pick<BrowserUnusedProgram, "callerRange" | "callAstSha256" | "consumerRoute">>,
): BrowserUnusedProgram[] {
  const tailSpan = inspected.span(tail.span);
  return [
    {
      ...common,
      role: "node-function-parameters",
      start: first.start,
      end: last.end,
      removals: ranges.flatMap((range) => [
        { start: range.start, end: range.start + 1 },
        { start: range.end - 1, end: range.end },
      ]),
    },
    ...nodeFunctionBodyPrograms(resource, inspected, common.consumerRoute).map((program) => ({
      ...program,
      callerRange: common.callerRange,
      callAstSha256: common.callAstSha256,
    })),
    {
      ...common,
      role: "node-function-return",
      start: tailSpan.start + 2,
      end: tailSpan.end,
      removals: [],
    },
  ];
}
