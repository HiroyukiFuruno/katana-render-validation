import assert from "node:assert/strict";
import type { SpawnSyncReturns } from "node:child_process";

export class ImageSize {
  static parse(value: string): ImageSize {
    const [width, height] = value.trim().split(/\s+/).map(Number);
    assert(Number.isFinite(width), `ImageMagick identify parse failed: ${value.trim()}`);
    assert(Number.isFinite(height), `ImageMagick identify parse failed: ${value.trim()}`);
    return new ImageSize(ImageSize.partAt(width), ImageSize.partAt(height));
  }

  private static partAt(value: number | undefined): number {
    if (value === undefined) {
      throw new Error("ImageMagick identify result is incomplete");
    }
    return value;
  }

  constructor(
    public readonly width: number,
    public readonly height: number,
  ) {}

  similarityTo(other: ImageSize): number {
    return Math.min(
      ImageSize.axisSimilarity(this.width, other.width),
      ImageSize.axisSimilarity(this.height, other.height),
    );
  }

  coverageBy(candidate: ImageSize): number {
    return Math.min(
      ImageSize.coverageAxisSimilarity(this.width, candidate.width),
      ImageSize.coverageAxisSimilarity(this.height, candidate.height),
    );
  }

  private static axisSimilarity(left: number, right: number): number {
    return Math.min(left, right) / Math.max(left, right);
  }

  private static coverageAxisSimilarity(expected: number, actual: number): number {
    return Math.min(1, actual / expected);
  }
}

const ImageMetric = {
  parseNormalizedError(value: string): number {
    const match = value.match(/\(([-+]?\d*\.?\d+(?:e[-+]?\d+)?)\)/i);
    if (!match) {
      throw new Error(`ImageMagick metric parse failed: ${value.trim()}`);
    }
    return Number(ImageMetric.matchedValue(match));
  },

  matchedValue(match: RegExpMatchArray): string {
    const value = match.at(1);
    if (value === undefined) {
      throw new Error("ImageMagick metric result is incomplete");
    }
    return value;
  },
};

export class ImageMetricResult {
  constructor(
    private result: SpawnSyncReturns<string>,
    private metric: string,
  ) {}

  normalizedError(): number {
    this.throwIfFailed();
    return ImageMetric.parseNormalizedError(this.metricOutput());
  }

  private throwIfFailed() {
    if (!this.acceptedStatus()) {
      throw new Error(this.failureMessage());
    }
  }

  private acceptedStatus(): boolean {
    return [0, 1].includes(Number(this.result.status));
  }

  private failureMessage(): string {
    return (
      [this.result.stderr.trim(), `ImageMagick compare failed: ${this.metric}`].find(
        (it) => it.length > 0,
      ) ?? `ImageMagick compare failed: ${this.metric}`
    );
  }

  private metricOutput(): string {
    return [this.result.stderr, this.result.stdout].find((it) => it.length > 0) ?? "";
  }
}
