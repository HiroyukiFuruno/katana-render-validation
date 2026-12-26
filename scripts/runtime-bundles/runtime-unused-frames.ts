import type {
  RuntimeDefinitionProvenance,
  RuntimeFragmentInput,
} from "./runtime-source-provenance";
import type { RawUnusedSource } from "./runtime-unused-diagnostics";

export interface NormalizedFrame {
  start: number;
  end: number;
  assembledStart: number;
}
export interface Frame {
  input: RuntimeFragmentInput;
  start: number;
  end: number;
}

function transformedSource(input: RuntimeFragmentInput, raw: string): string {
  let end = 0;
  const parts: string[] = [];
  for (const removed of input.transformRemovals) {
    if (removed.start < end || removed.end < removed.start || removed.end > raw.length)
      throw new Error("invalid transform removal");
    parts.push(raw.slice(end, removed.start));
    end = removed.end;
  }
  parts.push(raw.slice(end));
  return parts.join("");
}

export function inputFrames(
  provenance: RuntimeDefinitionProvenance,
  rawSources: ReadonlyMap<string, RawUnusedSource>,
  assembledCode: string,
): Frame[] {
  const labels = provenance.generatedSpans.filter((span) => span.kind === "label");
  if (labels.length !== provenance.rawInputs.length) throw new Error("missing input frame");
  let previousEnd = 0;
  return provenance.rawInputs.map((input, index) => {
    const label = labels[index];
    const raw = rawSources.get(input.sourcePath);
    if (
      !label ||
      !raw ||
      input.occurrence !== index ||
      raw.sha256 !== input.sourceSha256 ||
      raw.code.length !== input.rawLength
    )
      throw new Error("missing/changed physical source");
    const prefix = `/* ${input.label} */\n`;
    if (assembledCode.slice(label.start, label.end) !== prefix)
      throw new Error("changed input label");
    const content = transformedSource(input, raw.code);
    const end = label.end + content.length;
    if (label.start < previousEnd || label.end < label.start)
      throw new Error("ambiguous input frames");
    previousEnd = end;
    if (assembledCode.slice(label.end, end) !== content) throw new Error("changed assembled input");
    return { input, start: label.end, end };
  });
}

export function normalizedInputFrames(
  provenance: RuntimeDefinitionProvenance,
  assembledCode: string,
): NormalizedFrame[] {
  const frames: NormalizedFrame[] = [];
  const parts: string[] = [];
  let assembled = 0;
  let normalized = 0;
  for (const removed of [...provenance.duplicateRemovals].sort((a, b) => a.start - b.start)) {
    if (
      !Number.isInteger(removed.start) ||
      !Number.isInteger(removed.end) ||
      removed.start < assembled ||
      removed.end < removed.start ||
      removed.end > assembledCode.length
    )
      throw new Error("invalid normalization removal");
    const retained = assembledCode.slice(assembled, removed.start);
    frames.push({
      start: normalized,
      end: normalized + retained.length,
      assembledStart: assembled,
    });
    parts.push(retained, "\n");
    normalized += retained.length + 1;
    assembled = removed.end;
  }
  const retained = assembledCode.slice(assembled);
  frames.push({
    start: normalized,
    end: normalized + retained.length,
    assembledStart: assembled,
  });
  parts.push(retained);
  if (parts.join("") !== provenance.code) throw new Error("changed normalization code/ranges");
  return frames;
}
