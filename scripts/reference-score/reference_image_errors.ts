import type { ImageSize } from "./reference_image_metrics";

export class PaintProjectedRasterDimensionsError extends Error {
  readonly referenceSize: ImageSize;
  readonly actualSize: ImageSize;

  constructor(
    readonly slug: string,
    referenceSize: ImageSize,
    actualSize: ImageSize,
  ) {
    super(`Paint projected raster dimensions differ for ${slug}`);
    this.name = "PaintProjectedRasterDimensionsError";
    this.referenceSize = referenceSize;
    this.actualSize = actualSize;
  }
}
