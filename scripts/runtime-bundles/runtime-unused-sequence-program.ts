import type { BrowserUnusedOrigin } from "./runtime-unused-browser";
import type { BrowserUnusedProgram } from "./runtime-unused-browser-program";
import type { RawUnusedSource } from "./runtime-unused-diagnostics";
import { inspectSequenceVmOwner, sequenceVmPaths } from "./runtime-unused-sequence-owner";

export function inspectSequenceVmPrograms(
  raw: ReadonlyMap<string, RawUnusedSource>,
): BrowserUnusedProgram[] {
  const owner = inspectSequenceVmOwner(raw),
    source = raw.get(sequenceVmPaths[0]);
  if (!source) throw new Error("missing sequence VM producer");
  return [
    {
      sourcePath: sequenceVmPaths[0],
      sourceSha256: source.sha256,
      role: "vm-source",
      mode: "sequence-vm-test",
      start: 0,
      end: source.code.length,
      removals: [],
      data: null,
    },
    {
      sourcePath: sequenceVmPaths[1],
      sourceSha256: owner.pins[1]?.sourceSha256 ?? "",
      role: "vm-result-literal",
      mode: "sequence-vm-test",
      start: owner.literalSpan.start + 1,
      end: owner.literalSpan.end - 1,
      removals: [],
      data: null,
      consumerRoute: owner.pins,
      callerRange: {
        sourcePath: sequenceVmPaths[1],
        sourceSha256: owner.pins[1]?.sourceSha256 ?? "",
        ...owner.callerRange,
      },
    },
  ];
}

function verifySequenceVmProvenance(
  programs: readonly BrowserUnusedProgram[],
  raw: ReadonlyMap<string, RawUnusedSource>,
) {
  if (JSON.stringify(programs) !== JSON.stringify(inspectSequenceVmPrograms(raw)))
    throw new Error("changed sequence VM provenance");
}

export function verifySequenceVmProjection(
  label: BrowserUnusedOrigin["projectionLabel"],
  programs: readonly BrowserUnusedProgram[],
  raw: ReadonlyMap<string, RawUnusedSource>,
) {
  if (label === "sequence-vm-test") verifySequenceVmProvenance(programs, raw);
}
