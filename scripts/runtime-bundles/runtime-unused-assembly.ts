import type { RuntimeDefinitionProvenance } from "./runtime-source-provenance";
import {
  type RawUnusedSource,
  resolveUnusedSpan,
  type UnusedDiagnostic,
  type UnusedRawOrigin,
  type UnusedStage,
} from "./runtime-unused-diagnostics";
import {
  type Frame,
  inputFrames,
  type NormalizedFrame,
  normalizedInputFrames,
} from "./runtime-unused-frames";
import { Lines, type Link, mapIndex, sourceMapSchema } from "./runtime-unused-source-map";

export class RuntimeUnusedOrigin {
  readonly assembled: string;
  private readonly assembly: Map<number, Link | null>;
  private readonly normalization: Map<number, Link | null>;
  private readonly frames: Frame[];
  private readonly normalizedFrames: NormalizedFrame[];
  private readonly assemblyOrigins: Map<number, Link & { occurrence: number }>;
  private readonly lines: Record<UnusedStage, Lines>;
  constructor(
    readonly provenance: RuntimeDefinitionProvenance,
    readonly raw: ReadonlyMap<string, RawUnusedSource>,
  ) {
    const normalization = sourceMapSchema.parse(JSON.parse(provenance.normalizationMap));
    if (
      normalization.sources.join("\0") !== "@runtime/assembled" ||
      normalization.sourcesContent.length !== 1
    )
      throw new Error("unknown normalization input");
    const assembled = normalization.sourcesContent[0];
    if (assembled === undefined) throw new Error("missing assembled input");
    this.assembled = assembled;
    this.lines = { normalized: new Lines(provenance.code), assembled: new Lines(assembled) };
    const sources = new Map([...raw].map(([name, source]) => [name, new Lines(source.code)]));
    sources.set(
      provenance.entrypoint.source,
      new Lines(
        assembled.slice(
          provenance.entrypoint.assembledRange.start,
          provenance.entrypoint.assembledRange.end,
        ),
      ),
    );
    this.assembly = mapIndex(
      sourceMapSchema.parse(JSON.parse(provenance.assemblyMap)),
      this.lines.assembled,
      sources,
    );
    this.normalization = mapIndex(
      normalization,
      this.lines.normalized,
      new Map([["@runtime/assembled", this.lines.assembled]]),
    );
    this.frames = inputFrames(provenance, raw, assembled);
    this.normalizedFrames = normalizedInputFrames(provenance, assembled);
    this.assemblyOrigins = this.indexAssemblyOrigins();
  }

  private indexAssemblyOrigins(): Map<number, Link & { occurrence: number }> {
    const result = new Map<number, Link & { occurrence: number }>();
    let frameIndex = 0;
    let generatedIndex = 0;
    const generated = [...this.provenance.generatedSpans].sort((a, b) => a.start - b.start);
    for (const [at, link] of this.assembly) {
      while (generated[generatedIndex] && at >= (generated[generatedIndex]?.end ?? 0))
        generatedIndex++;
      const span = generated[generatedIndex];
      if (span && at >= span.start && at < span.end) continue;
      while (this.frames[frameIndex] && at >= (this.frames[frameIndex]?.end ?? 0)) frameIndex++;
      const frame = this.frames[frameIndex];
      const point = this.retainedAssemblyPoint(at, link, frame);
      if (point) result.set(at, point);
    }
    return result;
  }
  private retainedAssemblyPoint(
    at: number,
    link: Link | null,
    frame: Frame | undefined,
  ): (Link & { occurrence: number }) | null {
    if (!frame || !link || at < frame.start || frame.input.sourcePath !== link.source) return null;
    if (
      frame.input.transformRemovals.some(
        (range) => link.offset >= range.start && link.offset < range.end,
      )
    )
      return null;
    let expectedRaw = at - frame.start;
    for (const removed of frame.input.transformRemovals)
      if (expectedRaw >= removed.start) expectedRaw += removed.end - removed.start;
    if (link.offset !== expectedRaw) return null;
    if (this.raw.get(link.source)?.code[link.offset] !== this.assembled[at]) return null;
    return { ...link, occurrence: frame.input.occurrence };
  }
  private point(offset: number, stage: UnusedStage): Link & { occurrence: number } {
    let assembled = offset;
    if (stage === "normalized") {
      const link = this.normalization.get(offset);
      if (link?.source !== "@runtime/assembled") throw new Error("unmapped normalization position");
      const frame = this.normalizedFrames.find((part) => offset >= part.start && offset < part.end);
      if (!frame || link.offset !== frame.assembledStart + offset - frame.start)
        throw new Error("changed/virtual normalization mapping");
      assembled = link.offset;
      if (
        this.provenance.duplicateRemovals.some(
          (range) => assembled >= range.start && assembled < range.end,
        )
      )
        throw new Error("normalizer removed/virtual replacement");
    }
    const point = this.assemblyOrigins.get(assembled);
    if (!point) throw new Error("generated/virtual/transformed-out/unmapped position");
    if (this.raw.get(point.source)?.code[point.offset] !== this.lines[stage].code[offset])
      throw new Error("map/raw character mismatch");
    return point;
  }
  resolve(diagnostic: UnusedDiagnostic, stage: UnusedStage): UnusedRawOrigin {
    return resolveUnusedSpan(
      this.lines[stage],
      diagnostic,
      (offset) => this.point(offset, stage),
      this.raw,
    );
  }

  coverage(stage: UnusedStage) {
    const flags = this.frames.map((frame) => new Uint8Array(frame.input.rawLength));
    const table = stage === "normalized" ? this.normalization : this.assembly;
    for (const offset of table.keys()) {
      try {
        const point = this.point(offset, stage);
        const selected = flags[point.occurrence];
        if (selected) selected[point.offset] = 1;
      } catch {
        /* 未帰属点はcoveredへ昇格せず残す。 */
      }
    }
    return this.frames.map((frame, index) => {
      const units = flags[index];
      if (!units) throw new Error("missing coverage frame");
      let mapped = 0;
      for (const unit of units) mapped += unit;
      return {
        occurrence: frame.input.occurrence,
        sourcePath: frame.input.sourcePath,
        sourceSha256: frame.input.sourceSha256,
        rawUtf16: units.length,
        mappedUtf16: mapped,
        uncoveredUtf16: units.length - mapped,
        transformOut: frame.input.transformRemovals,
      };
    });
  }
}
