import {
  type BrowserUnusedProgram,
  validProjectionProgram,
} from "./runtime-unused-browser-program";
import {
  type RawUnusedSource,
  resolveUnusedSpan,
  type UnusedDiagnostic,
  type UnusedRawOrigin,
  type UnusedStage,
} from "./runtime-unused-diagnostics";
import { verifyNodeFunctionProvenance } from "./runtime-unused-node-origin";
import { verifySequenceVmProjection } from "./runtime-unused-sequence-program";
import { Lines, type Link, mapIndex, sourceMapSchema } from "./runtime-unused-source-map";
import { verifySharedSvgCaptureProvenance } from "./runtime-unused-svg-program";

export class BrowserUnusedOrigin {
  readonly provenance: { code: string };
  private readonly lines: Lines;
  private readonly points = new Map<number, Link & { occurrence: number }>();
  constructor(
    readonly assembled: string,
    readonly map: string,
    readonly programs: readonly BrowserUnusedProgram[],
    readonly raw: ReadonlyMap<string, RawUnusedSource>,
    readonly projectionLabel:
      | "browser"
      | "rust-native-width"
      | "node-function"
      | "shared-svg-capture"
      | "sequence-vm-test" = "browser",
  ) {
    if (programs.some((program) => !validProjectionProgram(program, projectionLabel)))
      throw new Error("wrong projection program realm");
    if (
      projectionLabel === "node-function" &&
      programs.map((program) => program.role).join("/") !==
        "node-function-parameters/node-function-body/node-function-body/node-function-return"
    )
      throw new Error("unknown node Function program order");
    if (projectionLabel === "node-function") verifyNodeFunctionProvenance(programs, raw, assembled);
    if (projectionLabel === "shared-svg-capture") verifySharedSvgCaptureProvenance(programs, raw);
    verifySequenceVmProjection(projectionLabel, programs, raw);
    this.provenance = { code: assembled };
    this.lines = new Lines(assembled);
    const sources = new Map([...raw].map(([name, source]) => [name, new Lines(source.code)]));
    const table = mapIndex(sourceMapSchema.parse(JSON.parse(map)), this.lines, sources);
    let generated = 0;
    for (const [occurrence, program] of programs.entries()) {
      generated = this.indexProgram(program, occurrence, generated, table);
      if (occurrence < programs.length - 1) {
        const separator = projectionLabel === "node-function" ? "\n" : "\n;\n";
        if (assembled.slice(generated, generated + separator.length) !== separator)
          throw new Error("changed browser program separator");
        generated += separator.length;
      }
    }
    if (generated !== assembled.length) throw new Error("unknown browser projection tail");
  }
  private indexProgram(
    program: BrowserUnusedProgram,
    occurrence: number,
    generated: number,
    table: ReadonlyMap<number, Link | null>,
  ): number {
    const source = this.raw.get(program.sourcePath);
    if (
      !source ||
      source.sha256 !== program.sourceSha256 ||
      program.start < 0 ||
      program.end > source.code.length ||
      program.start >= program.end
    )
      throw new Error("missing/changed browser program");
    const { body, positions } = browserRetainedProgram(program, source.code);
    const { prefix, suffix } = unusedProgramAffixes(program, this.projectionLabel, occurrence);
    if (
      this.assembled.slice(generated, generated + prefix.length + body.length + suffix.length) !==
      prefix + body + suffix
    )
      throw new Error("changed browser projection/program order");
    for (const [index, offset] of positions.entries()) {
      const at = generated + prefix.length + index;
      const link = table.get(at);
      if (
        link?.source === program.sourcePath &&
        link.offset === offset &&
        source.code[offset] === this.assembled[at]
      )
        this.points.set(at, { ...link, occurrence });
    }
    return generated + prefix.length + body.length + suffix.length;
  }
  private point(offset: number) {
    const point = this.points.get(offset);
    if (!point) throw new Error("generated/virtual/type-erased/unmapped browser position");
    return point;
  }
  resolve(diagnostic: UnusedDiagnostic, stage: UnusedStage): UnusedRawOrigin {
    if (stage !== "assembled") throw new Error("browser programs are not normalized");
    return resolveUnusedSpan(this.lines, diagnostic, (offset) => this.point(offset), this.raw);
  }
  coverage(stage: UnusedStage) {
    if (stage !== "assembled") throw new Error("browser programs are not normalized");
    const mapped = this.programs.map(() => 0);
    for (const point of this.points.values())
      mapped[point.occurrence] = (mapped[point.occurrence] ?? 0) + 1;
    return this.programs.map((program, occurrence) => ({
      occurrence,
      sourcePath: program.sourcePath,
      sourceSha256: program.sourceSha256,
      rawUtf16: program.end - program.start,
      mappedUtf16: mapped[occurrence] ?? 0,
      uncoveredUtf16: program.end - program.start - (mapped[occurrence] ?? 0),
      transformOut: program.removals,
      programRole: program.role,
      mode: program.mode,
      rawRange: { start: program.start, end: program.end },
      ...(["node-function", "shared-svg-capture", "sequence-vm-test"].includes(this.projectionLabel)
        ? {
            fullSourceUtf16: this.raw.get(program.sourcePath)?.code.length,
            sourceClosureComplete: false,
          }
        : {}),
    }));
  }
}

function browserRetainedProgram(program: BrowserUnusedProgram, code: string) {
  let rawAt = program.start;
  const retained: string[] = [];
  const positions: number[] = [];
  for (const removed of [...program.removals, { start: program.end, end: program.end }]) {
    if (removed.start < rawAt || removed.end < removed.start || removed.end > program.end)
      throw new Error("unknown browser type erasure");
    retained.push(code.slice(rawAt, removed.start));
    for (let offset = rawAt; offset < removed.start; offset++) positions.push(offset);
    rawAt = removed.end;
  }
  return { body: retained.join(""), positions };
}

export function unusedProgramAffixes(
  program: BrowserUnusedProgram,
  label: BrowserUnusedOrigin["projectionLabel"],
  occurrence: number,
) {
  const comment = `/* ${label} ${program.role}: ${program.sourcePath} */\n`;
  // VMの文字列評価は値を返す。literal本体だけをrawへ写し、返値wrapperは仮想に保つ。
  if (label === "sequence-vm-test" && program.role === "vm-result-literal")
    return { prefix: `${comment}(function(){return `, suffix: ";})();" };
  if (label !== "node-function")
    return {
      prefix: comment + (program.role === "callback" ? "(" : ""),
      suffix: program.role === "callback" ? ");" : "",
    };
  return {
    prefix: (occurrence === 0 ? "(function(" : occurrence === 1 ? "){\n" : "") + comment,
    suffix: occurrence === 3 ? "\n});" : "",
  };
}
