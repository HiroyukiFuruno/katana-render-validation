import { execFileSync } from "node:child_process";
import path from "node:path";
import type { ReferenceImageCommands } from "./reference_image_commands";
import { PaintProjectedRasterDimensionsError } from "./reference_image_errors";
import { unionBounds } from "./reference_image_geometry";
import { ImageSize } from "./reference_image_metrics";
import type {
  GeometryImageComparison,
  PaintProjectedImageComparison,
  RgbChannelEdgeSupportComparison,
} from "./reference_image_types";

export class ReferenceImageComparisons {
  constructor(private readonly commands: ReferenceImageCommands) {}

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
    const officialSize = this.imageSize(official);
    const candidateSize = this.imageSize(candidate);
    const width = Math.max(officialSize.width, candidateSize.width);
    const height = Math.max(officialSize.height, candidateSize.height);
    const officialPadded = path.join(workDir, `${slug}-official-raw-padded.png`);
    const candidatePadded = path.join(workDir, `${slug}-candidate-raw-padded.png`);
    this.commands.padRawImage(official, width, height, officialPadded);
    this.commands.padRawImage(candidate, width, height, candidatePadded);
    const canvasRmseScore = this.commands.scoreMetric("RMSE", officialPadded, candidatePadded);
    const canvasMaeScore = this.commands.scoreMetric("MAE", officialPadded, candidatePadded);
    const dimensionScore = officialSize.similarityTo(candidateSize) * 100;
    const bounds = [
      this.commands.foregroundBoundsForDrawio(officialPadded),
      this.commands.foregroundBoundsForDrawio(candidatePadded),
    ];
    const foreground = bounds.filter((bound) => bound.width > 0 && bound.height > 0);
    if (foreground.length === 0) {
      return {
        canvasRmseScore,
        canvasMaeScore,
        contentRmseScore: 100,
        contentMaeScore: 100,
        dimensionScore,
      };
    }
    const roi = unionBounds(foreground, new ImageSize(width, height));
    const officialCrop = path.join(workDir, `${slug}-official-raw-content.png`);
    const candidateCrop = path.join(workDir, `${slug}-candidate-raw-content.png`);
    this.commands.cropAt(officialPadded, roi, officialCrop);
    this.commands.cropAt(candidatePadded, roi, candidateCrop);
    return {
      canvasRmseScore,
      canvasMaeScore,
      contentRmseScore: this.commands.scoreMetric("RMSE", officialCrop, candidateCrop),
      contentMaeScore: this.commands.scoreMetric("MAE", officialCrop, candidateCrop),
      dimensionScore,
    };
  }

  imageSize(input: string): ImageSize {
    const result = execFileSync("magick", ["identify", "-format", "%w %h", input], {
      encoding: "utf8",
    });
    return ImageSize.parse(result);
  }

  compareGeometryImages(
    left: string,
    right: string,
    workDir: string,
    slug: string,
  ): GeometryImageComparison {
    const leftSize = this.imageSize(left),
      rightSize = this.imageSize(right);
    if (leftSize.width !== rightSize.width || leftSize.height !== rightSize.height) {
      throw new Error(`Neutral geometry raster dimensions differ for ${slug}`);
    }
    const bounds = [this.commands.foregroundBounds(left), this.commands.foregroundBounds(right)];
    if (bounds.some((bound) => bound.width < 2 || bound.height < 2)) {
      throw new Error(`Neutral geometry raster has no measurable foreground for ${slug}`);
    }
    const roi = unionBounds(bounds, leftSize);
    const officialCrop = path.join(workDir, `${slug}-official-roi.png`),
      candidateCrop = path.join(workDir, `${slug}-candidate-roi.png`);
    this.commands.cropAt(left, roi, officialCrop);
    this.commands.cropAt(right, roi, candidateCrop);
    return {
      fullCanvasScore: this.commands.scoreMetric("RMSE", left, right),
      foregroundUnionScore: this.commands.scoreMetric("RMSE", officialCrop, candidateCrop),
      roi,
      width: leftSize.width,
      height: leftSize.height,
    };
  }

  compareRgbChannelEdgeSupportImages(
    officialPng: string,
    actualPng: string,
    workDir: string,
    slug: string,
  ): RgbChannelEdgeSupportComparison {
    const officialSize = this.imageSize(officialPng),
      actualSize = this.imageSize(actualPng);
    if (officialSize.width !== actualSize.width || officialSize.height !== actualSize.height) {
      throw new Error(`Actual PNG dimensions differ for ${slug}`);
    }
    const officialEdges = path.join(workDir, `${slug}-official-rgb-edges.png`),
      actualEdges = path.join(workDir, `${slug}-actual-rgb-edges.png`);
    this.commands.writeRgbChannelEdgeSupport(officialPng, officialEdges);
    this.commands.writeRgbChannelEdgeSupport(actualPng, actualEdges);
    const comparison = this.compareGeometryImages(officialEdges, actualEdges, workDir, slug);
    return {
      policy: "rgb-channel-edge-support-v1",
      ...comparison,
      score: Math.min(comparison.fullCanvasScore, comparison.foregroundUnionScore),
    };
  }

  comparePaintProjectedImages(
    projectedReference: string,
    candidate: string,
    workDir: string,
    slug: string,
  ): PaintProjectedImageComparison {
    const referenceSize = this.imageSize(projectedReference),
      candidateSize = this.imageSize(candidate);
    if (
      referenceSize.width !== candidateSize.width ||
      referenceSize.height !== candidateSize.height
    ) {
      throw new PaintProjectedRasterDimensionsError(slug, referenceSize, candidateSize);
    }
    const bounds = [
      this.commands.foregroundBounds(projectedReference),
      this.commands.foregroundBounds(candidate),
    ];
    if (bounds.some((bound) => bound.width < 2 || bound.height < 2)) {
      throw new Error(`Paint projected raster has no measurable foreground for ${slug}`);
    }
    const roi = unionBounds(bounds, referenceSize);
    const referenceCrop = path.join(workDir, `${slug}-projected-reference-roi.png`),
      candidateCrop = path.join(workDir, `${slug}-candidate-source-roi.png`);
    this.commands.cropAt(projectedReference, roi, referenceCrop);
    this.commands.cropAt(candidate, roi, candidateCrop);
    const fullCanvasRmseScore = this.commands.scoreMetric("RMSE", projectedReference, candidate),
      fullCanvasMaeScore = this.commands.scoreMetric("MAE", projectedReference, candidate),
      contentRmseScore = this.commands.scoreMetric("RMSE", referenceCrop, candidateCrop),
      contentMaeScore = this.commands.scoreMetric("MAE", referenceCrop, candidateCrop);
    return {
      fullCanvasRmseScore,
      fullCanvasMaeScore,
      contentRmseScore,
      contentMaeScore,
      score: Math.min(fullCanvasRmseScore, fullCanvasMaeScore, contentRmseScore, contentMaeScore),
      roi,
      width: referenceSize.width,
      height: referenceSize.height,
    };
  }
}
