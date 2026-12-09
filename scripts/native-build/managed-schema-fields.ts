import { z } from "zod";

export const digest = z.string().regex(/^[0-9a-f]{64}$/);
export const natural = z.number().int().nonnegative().safe();
export const positive = natural.positive();
export const ns = z.string().regex(/^(0|[1-9][0-9]*)$/);
export const strings = z.array(z.string());
export const environment = z.record(z.string(), z.string());
export const managedFileSchema = z
  .object({ path: z.string(), sha256: digest, size: natural })
  .strict();
