import { expect, test } from "bun:test";
import { inspectUnusedBiomeReport } from "./runtime-unused-biome";
import type { UnusedDiagnostic } from "./runtime-unused-origin";

function diagnosticAt(code: string, start: number, length = 12): UnusedDiagnostic {
  const point = (offset: number) => {
    const prefix = code.slice(0, offset);
    return {
      line: prefix.split("\n").length,
      column: Array.from(prefix.slice(prefix.lastIndexOf("\n") + 1)).length + 1,
    };
  };
  return {
    severity: "warning",
    category: "lint/correctness/noUnusedVariables",
    message: "unused",
    location: { path: "context.js", start: point(start), end: point(start + length) },
  };
}
test.each(["truncated", "unknown-category", "count", "exit", "missing"])(
  "Biome %s report remains failclosed",
  (kind) => {
    const diagnostic = diagnosticAt("unusedMarker", 0);
    const report = {
      summary: {
        warnings: kind === "count" ? 2 : 1,
        errors: 0,
        diagnosticsNotPrinted: kind === "truncated" ? 1 : 0,
      },
      diagnostics: kind === "missing" ? [] : [diagnostic],
    };
    if (kind === "unknown-category") diagnostic.category = "lint/unknown";
    expect(() => inspectUnusedBiomeReport(report, kind === "exit" ? 0 : 1)).toThrow();
  },
);

test("real warning report remains a warning and empty success has complete summary", () => {
  const diagnostic = diagnosticAt("unusedMarker", 0);
  expect(
    inspectUnusedBiomeReport(
      { summary: { warnings: 1, errors: 0, diagnosticsNotPrinted: 0 }, diagnostics: [diagnostic] },
      1,
    ),
  ).toHaveLength(1);
  expect(
    inspectUnusedBiomeReport(
      { summary: { warnings: 0, errors: 0, diagnosticsNotPrinted: 0 }, diagnostics: [] },
      0,
    ),
  ).toEqual([]);
});
