import { createHash } from "node:crypto";
import { z } from "zod";
import type { Lines, Link } from "./runtime-unused-source-map";

export const unusedDiagnosticSchema = z.object({
  severity: z.enum(["warning", "error", "information"]),
  category: z.string(),
  message: z.string(),
  location: z.object({
    path: z.string(),
    start: z.object({ line: z.number().int().positive(), column: z.number().int().positive() }),
    end: z.object({ line: z.number().int().positive(), column: z.number().int().positive() }),
  }),
});
export type UnusedDiagnostic = z.infer<typeof unusedDiagnosticSchema>;
export type RawUnusedSource = Readonly<{ code: string; sha256: string }>;
export type UnusedStage = "normalized" | "assembled";
export interface UnusedRawOrigin {
  sourcePath: string;
  sourceSha256: string;
  occurrence: number;
  start: number;
  end: number;
}

export function physicalUnusedSource(bytes: Uint8Array): RawUnusedSource {
  return {
    code: new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes),
    sha256: createHash("sha256").update(bytes).digest("hex"),
  };
}

export function resolveUnusedSpan(
  lines: Lines,
  diagnostic: UnusedDiagnostic,
  point: (offset: number) => Link & { occurrence: number },
  raw: ReadonlyMap<string, RawUnusedSource>,
): UnusedRawOrigin {
  const start = lines.biome(diagnostic.location.start.line, diagnostic.location.start.column);
  const end = lines.biome(diagnostic.location.end.line, diagnostic.location.end.column);
  if (end <= start) throw new Error("invalid diagnostic span");
  const first = point(start);
  for (let offset = start; offset < end; offset++) {
    const current = point(offset);
    if (
      current.source !== first.source ||
      current.occurrence !== first.occurrence ||
      current.offset !== first.offset + offset - start
    )
      throw new Error("discontinuous/ambiguous diagnostic span");
  }
  const source = raw.get(first.source);
  if (!source) throw new Error("missing raw source");
  return {
    sourcePath: first.source,
    sourceSha256: source.sha256,
    occurrence: first.occurrence,
    start: first.offset,
    end: first.offset + end - start,
  };
}
