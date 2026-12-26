import { z } from "zod";
import type { BrowserUnusedProgram } from "./runtime-unused-browser-program";
import type { RawUnusedSource } from "./runtime-unused-diagnostics";
import { nodeFunctionRangeSchema, nodeFunctionSourceSchema } from "./runtime-unused-program-schema";
import { inspectSharedSvgCaptureCallback } from "./runtime-unused-svg-callback";
import { inspectSharedSvgCaptureCallers } from "./runtime-unused-svg-callers";
import { sharedSvgLiveRoute, sharedSvgPhysicalSources } from "./runtime-unused-svg-sources";

export function inspectSharedSvgCaptureProgram(
  raw: ReadonlyMap<string, RawUnusedSource>,
): BrowserUnusedProgram {
  const sources = sharedSvgPhysicalSources(raw);
  const official = sources[0],
    raster = sources[1],
    helper = sources[2];
  if (!official || !raster || !helper) throw new Error("missing shared SVG source route");
  return {
    sourcePath: helper.sourcePath,
    sourceSha256: helper.sourceSha256,
    role: "callback",
    mode: "shared-svg-capture",
    ...inspectSharedSvgCaptureCallback(helper.code),
    consumerRoute: sharedSvgLiveRoute(sources),
    captureCallers: inspectSharedSvgCaptureCallers(official, raster),
  };
}

export const sharedSvgProgramSchema = nodeFunctionSourceSchema
  .extend({
    role: z.literal("callback"),
    mode: z.literal("shared-svg-capture"),
    start: z.number().int().nonnegative(),
    end: z.number().int().nonnegative(),
    removals: z.array(nodeFunctionRangeSchema),
    data: z.string(),
    runtimeAstSha256: z.string().regex(/^[a-f0-9]{64}$/),
    callAstSha256: z.string().regex(/^[a-f0-9]{64}$/),
    consumerRoute: z.array(nodeFunctionSourceSchema),
    captureCallers: z.array(
      nodeFunctionSourceSchema
        .extend(nodeFunctionRangeSchema.shape)
        .extend({
          callAstSha256: z.string().regex(/^[a-f0-9]{64}$/),
          mode: z.enum(["officialFallback", "strictViewBox"]),
          strictSource: z.string(),
        })
        .strict(),
    ),
  })
  .strict();

export function verifySharedSvgCaptureProvenance(
  programs: readonly BrowserUnusedProgram[],
  raw: ReadonlyMap<string, RawUnusedSource>,
) {
  const expected = inspectSharedSvgCaptureProgram(raw);
  if (
    programs.length !== 1 ||
    !programs[0] ||
    JSON.stringify(sharedSvgProgramSchema.parse(programs[0])) !==
      JSON.stringify(sharedSvgProgramSchema.parse(expected))
  )
    throw new Error("changed shared SVG provenance metadata");
}
