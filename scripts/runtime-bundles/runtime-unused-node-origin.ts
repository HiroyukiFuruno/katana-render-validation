import { createHash } from "node:crypto";
import { compilerExpression } from "./runtime-unused-ast";
import type { BrowserUnusedProgram } from "./runtime-unused-browser-program";
import type { RawUnusedSource } from "./runtime-unused-diagnostics";
import { nodeFunctionParameters, nodeFunctionRoute } from "./runtime-unused-node-builder";
import { inspectNodeFunctionPrograms } from "./runtime-unused-node-programs";
import { nodeFunctionProgramSchema } from "./runtime-unused-program-schema";

export function nodeFunctionRuntimeAst(
  programs: readonly BrowserUnusedProgram[],
  raw: ReadonlyMap<string, RawUnusedSource>,
  code: string,
) {
  const body = programs
    .slice(1)
    .map((program) => {
      const source = raw.get(program.sourcePath);
      if (!source) throw new Error("missing node Function program resource");
      return source.code.slice(program.start, program.end);
    })
    .join("\n");
  const runtimeAst = compilerExpression(
    `(function(${nodeFunctionParameters.join(",")}){\n${body}\n});`,
  );
  if (compilerExpression(code) !== runtimeAst) throw new Error("node Function runtime AST changed");
  const runtimeAstSha256 = createHash("sha256").update(runtimeAst).digest("hex");
  return runtimeAstSha256;
}

export function verifyNodeFunctionProvenance(
  programs: readonly BrowserUnusedProgram[],
  raw: ReadonlyMap<string, RawUnusedSource>,
  code: string,
) {
  const producer = raw.get(nodeFunctionRoute[0].sourcePath);
  const resource = raw.get(nodeFunctionRoute[1].sourcePath);
  if (!producer || !resource) throw new Error("missing node Function provenance source");
  const expected = inspectNodeFunctionPrograms(producer, resource);
  const runtimeAstSha256 = nodeFunctionRuntimeAst(expected, raw, code);
  const bound = expected.map((program) => ({ ...program, runtimeAstSha256 }));
  if (
    JSON.stringify(programs.map((program) => nodeFunctionProgramSchema.parse(program))) !==
    JSON.stringify(bound.map((program) => nodeFunctionProgramSchema.parse(program)))
  )
    throw new Error("changed node Function provenance metadata");
}
