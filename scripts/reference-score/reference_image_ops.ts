import type { DiagramThemeName } from "./diagram_theme";
import type { CropRect } from "./reference_compare_options";
import { ReferenceImageCommands } from "./reference_image_commands";
import { ReferenceImageComparisons } from "./reference_image_comparisons";
import type { ImageSize } from "./reference_image_metrics";
import { ReferenceImageRender } from "./reference_image_render";
import type {
  GeometryImageComparison,
  NormalizedPair,
  PaintProjectedImageComparison,
  RgbChannelEdgeSupportComparison,
} from "./reference_image_types";
import type { ReferencePair } from "./reference_pair";

export { PaintProjectedRasterDimensionsError } from "./reference_image_errors";
export { ImageSize } from "./reference_image_metrics";
export type {
  GeometryImageComparison,
  NormalizedPair,
  PaintProjectedImageComparison,
  RgbChannelEdgeSupportComparison,
} from "./reference_image_types";

export class MagickOps {
  private readonly render: ReferenceImageRender;
  private readonly commands: ReferenceImageCommands;
  private readonly comparisons: ReferenceImageComparisons;

  constructor(outputDir: string, crop: CropRect | null, themeName: DiagramThemeName) {
    this.render = new ReferenceImageRender(outputDir, crop, themeName);
    this.commands = new ReferenceImageCommands(this.render.theme);
    this.comparisons = new ReferenceImageComparisons(this.commands);
  }

  prepare() {
    this.render.prepare();
  }

  renderPair(pair: ReferencePair): NormalizedPair {
    return this.render.renderPair(pair);
  }

  renderContactSheet(pairImages: string[]): string {
    return this.render.renderContactSheet(pairImages);
  }

  compareNormalizedError(metric: string, left: string, right: string): number {
    return this.commands.compareNormalizedError(metric, left, right);
  }

  compareDrawioRawImages(
    official: string,
    candidate: string,
    workDir: string,
    slug: string,
  ): {
    canvasRmseScore: number;
    canvasMaeScore: number;
    contentRmseScore: number;
    contentMaeScore: number;
    dimensionScore: number;
  } {
    return this.comparisons.compareDrawioRawImages(official, candidate, workDir, slug);
  }

  imageSize(input: string): ImageSize {
    return this.comparisons.imageSize(input);
  }

  compareGeometryImages(
    left: string,
    right: string,
    workDir: string,
    slug: string,
  ): GeometryImageComparison {
    return this.comparisons.compareGeometryImages(left, right, workDir, slug);
  }

  compareRgbChannelEdgeSupportImages(
    officialPng: string,
    actualPng: string,
    workDir: string,
    slug: string,
  ): RgbChannelEdgeSupportComparison {
    return this.comparisons.compareRgbChannelEdgeSupportImages(
      officialPng,
      actualPng,
      workDir,
      slug,
    );
  }

  comparePaintProjectedImages(
    projectedReference: string,
    candidate: string,
    workDir: string,
    slug: string,
  ): PaintProjectedImageComparison {
    return this.comparisons.comparePaintProjectedImages(
      projectedReference,
      candidate,
      workDir,
      slug,
    );
  }
}

export function prepareReferenceImageOps(options: {
  outputDir: string;
  katanaCrop: CropRect | null;
  theme: DiagramThemeName;
}): MagickOps {
  const magick = new MagickOps(options.outputDir, options.katanaCrop, options.theme);
  magick.prepare();
  return magick;
}

export function renderAndScoreReferencePairs<Baseline, Score>(
  pairs: ReferencePair[],
  magick: MagickOps,
  loadBaselines: () => Baseline[],
  score: (normalized: NormalizedPair[], baselines: Baseline[]) => Score,
): { normalized: NormalizedPair[]; scores: Score } {
  const normalized = pairs.map((pair) => magick.renderPair(pair));
  return { normalized, scores: score(normalized, loadBaselines()) };
}
