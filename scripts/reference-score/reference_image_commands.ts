import { execFileSync, spawnSync } from "node:child_process";
import type { DiagramTheme } from "./diagram_theme";
import { parseTrimGeometry } from "./reference_image_geometry";
import { ImageMetricResult } from "./reference_image_metrics";
import type { GeometryImageComparison } from "./reference_image_types";

export function magick(args: string[]) {
  execFileSync("magick", args, { stdio: "inherit" });
}

export class ReferenceImageCommands {
  constructor(private readonly theme: DiagramTheme) {}

  compareNormalizedError(metric: string, left: string, right: string): number {
    const result = spawnSync("magick", ["compare", "-metric", metric, left, right, "null:"], {
      encoding: "utf8",
    });
    return new ImageMetricResult(result, metric).normalizedError();
  }

  padRawImage(input: string, width: number, height: number, output: string) {
    magick([
      input,
      "-background",
      this.theme.canvasBackground,
      "-gravity",
      "northwest",
      "-extent",
      `${width}x${height}`,
      output,
    ]);
  }

  scoreMetric(metric: string, left: string, right: string): number {
    return Math.max(0, 100 * (1 - this.compareNormalizedError(metric, left, right)));
  }

  writeRgbChannelEdgeSupport(input: string, output: string) {
    // RGB各chのEdgeを結合し、明度差や色相差を形状scoreへ混ぜず輪郭位置を残す。
    magick([
      input,
      "-background",
      this.theme.canvasBackground,
      "-alpha",
      "remove",
      "-alpha",
      "off",
      "-channel",
      "RGB",
      "-separate",
      "+channel",
      "-morphology",
      "Edge",
      "Diamond:1",
      "-evaluate-sequence",
      "max",
      "-threshold",
      "0",
      output,
    ]);
  }

  foregroundBounds(input: string): { x: number; y: number; width: number; height: number } {
    const geometry = execFileSync(
      "magick",
      [input, "-fuzz", "0%", "-trim", "-format", "%wx%h%X%Y", "info:"],
      { encoding: "utf8" },
    );
    return parseTrimGeometry(geometry);
  }

  foregroundBoundsForDrawio(input: string): {
    x: number;
    y: number;
    width: number;
    height: number;
  } {
    const geometry = execFileSync(
      "magick",
      [input, "-fuzz", "0%", "-trim", "-format", "%wx%h%X%Y", "info:"],
      { encoding: "utf8" },
    ).trim();
    if (/^1x1-1-1$/.test(geometry)) return { x: 0, y: 0, width: 0, height: 0 };
    return parseTrimGeometry(geometry);
  }

  cropAt(input: string, roi: GeometryImageComparison["roi"], output: string) {
    magick([input, "-crop", `${roi.width}x${roi.height}+${roi.x}+${roi.y}`, "+repage", output]);
  }
}
