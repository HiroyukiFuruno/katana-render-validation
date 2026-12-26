import { parseSync, transformSync } from "@swc/core";
import { z } from "zod";

export const astObject = z.record(z.string(), z.unknown());
export const astSpan = z.object({
  start: z.number().int().positive(),
  end: z.number().int().positive(),
});
export function browserAstNodes(
  value: unknown,
  method = "",
  owner: Record<string, unknown> | null = null,
): { node: Record<string, unknown>; method: string; owner: Record<string, unknown> | null }[] {
  if (Array.isArray(value)) return value.flatMap((child) => browserAstNodes(child, method, owner));
  const parsed = astObject.safeParse(value);
  if (!parsed.success) return [];
  const node = parsed.data;
  if (node.type === "ClassMethod" || node.type === "MethodProperty") {
    owner = node;
    const key = astObject.parse(node.key);
    method = key.type === "Identifier" && typeof key.value === "string" ? key.value : "";
  }
  return [
    { node, method, owner },
    ...Object.entries(node)
      .filter(([key]) => key !== "span")
      .flatMap(([, child]) => browserAstNodes(child, method, owner)),
  ];
}
export function compilerExpression(code: string): string {
  const compiled = transformSync(code, {
    jsc: { parser: { syntax: "typescript" }, target: "es2022" },
    module: { type: "es6" },
  }).code;
  return JSON.stringify(parseSync(compiled, { syntax: "ecmascript" }), (key, value: unknown) =>
    ["span", "ctxt", "raw"].includes(key) ? undefined : value,
  );
}

export const pageIdentifier = z.object({
  type: z.literal("Identifier"),
  value: z.string(),
  ctxt: z.number().int().nonnegative(),
  span: astSpan,
});

export function nodeFunctionSpan(code: string, start: number, span: unknown) {
  const range = astSpan.parse(span);
  const bytes = Buffer.from(code);
  const offset = (at: number) =>
    new TextDecoder("utf-8", { fatal: true }).decode(bytes.subarray(0, at - start)).length;
  return { start: offset(range.start), end: offset(range.end) };
}
