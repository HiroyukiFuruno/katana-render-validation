import { z } from "zod";

export const nodeFunctionRangeSchema = z
  .object({ start: z.number().int().nonnegative(), end: z.number().int().nonnegative() })
  .strict();
export const nodeFunctionSourceSchema = z
  .object({ sourcePath: z.string(), sourceSha256: z.string().regex(/^[a-f0-9]{64}$/) })
  .strict();
export const nodeFunctionProgramSchema = nodeFunctionSourceSchema
  .extend({
    mode: z.literal("node-function-test"),
    role: z.enum(["node-function-parameters", "node-function-body", "node-function-return"]),
    start: z.number().int().nonnegative(),
    end: z.number().int().nonnegative(),
    removals: z.array(nodeFunctionRangeSchema),
    data: z.null(),
    runtimeAstSha256: z.string().regex(/^[a-f0-9]{64}$/),
    callAstSha256: z.string().regex(/^[a-f0-9]{64}$/),
    callerRange: nodeFunctionSourceSchema.extend(nodeFunctionRangeSchema.shape).strict(),
    consumerRoute: z.array(nodeFunctionSourceSchema),
  })
  .strict();
