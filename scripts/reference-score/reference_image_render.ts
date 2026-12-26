import fs from "node:fs";
import path from "node:path";
import { DiagramTheme, type DiagramThemeName } from "./diagram_theme";
import type { CropRect } from "./reference_compare_options";
import { magick } from "./reference_image_commands";
import type { NormalizedPair } from "./reference_image_types";
import type { ReferencePair } from "./reference_pair";

export class ReferenceImageRender {
  private workDir: string;
  readonly theme: DiagramTheme;

  constructor(
    private outputDir: string,
    private crop: CropRect | null,
    themeName: DiagramThemeName,
  ) {
    this.workDir = path.join(outputDir, "work");
    this.theme = DiagramTheme.parse(themeName);
  }

  prepare() {
    fs.rmSync(this.outputDir, { recursive: true, force: true });
    fs.mkdirSync(path.join(this.outputDir, "pairs"), { recursive: true });
    fs.mkdirSync(this.workDir, { recursive: true });
  }

  renderPair(pair: ReferencePair): NormalizedPair {
    const normalized = this.normalizedPair(pair);
    this.normalizeOfficial(pair.officialPath, normalized.officialCanvasPath);
    this.normalizeKatana(pair.katanaPath, normalized.katanaCanvasPath);
    this.normalizeContent(normalized.officialCanvasPath, normalized.officialContentPath);
    this.normalizeContent(normalized.katanaCanvasPath, normalized.katanaContentPath);
    magick([
      normalized.officialCanvasPath,
      normalized.katanaCanvasPath,
      "+append",
      normalized.pairImagePath,
    ]);
    return normalized;
  }

  renderContactSheet(pairImages: string[]): string {
    const rows: string[] = [];
    for (let index = 0; index < pairImages.length; index += 2) {
      rows.push(this.renderContactRow(pairImages, index, rows.length));
    }
    const output = path.join(this.outputDir, "contact-sheet.png");
    magick([...rows, "-background", this.theme.canvasBackground, "-append", output]);
    return output;
  }

  private normalizedPair(pair: ReferencePair): NormalizedPair {
    return {
      pair,
      officialCanvasPath: path.join(this.workDir, `${pair.slug}-official.png`),
      katanaCanvasPath: path.join(this.workDir, `${pair.slug}-katana.png`),
      officialContentPath: path.join(this.workDir, `${pair.slug}-official-content.png`),
      katanaContentPath: path.join(this.workDir, `${pair.slug}-katana-content.png`),
      pairImagePath: path.join(this.outputDir, "pairs", `${pair.slug}.png`),
    };
  }

  private normalizeOfficial(input: string, output: string) {
    this.normalizeCanvas(input, [], output);
  }

  private normalizeKatana(input: string, output: string) {
    const cropArgs = this.crop === null ? [] : ["-crop", this.crop.toMagickArg(), "+repage"];
    this.normalizeCanvas(input, cropArgs, output);
  }

  private normalizeCanvas(input: string, preArgs: string[], output: string) {
    magick([input, ...preArgs, ...this.canvasArgs(), output]);
  }

  private normalizeContent(input: string, output: string) {
    magick([input, "-fuzz", "4%", "-trim", "+repage", ...this.canvasArgs(), output]);
  }

  private canvasArgs(): string[] {
    return [
      "-resize",
      "760x423",
      "-background",
      this.theme.canvasBackground,
      "-gravity",
      "center",
      "-extent",
      "760x423",
    ];
  }

  private renderContactRow(pairImages: string[], index: number, rowIndex: number): string {
    const row = path.join(this.workDir, `row-${String(rowIndex).padStart(2, "0")}.png`);
    magick([
      this.firstImage(pairImages, index),
      this.secondImage(pairImages, index),
      "-background",
      this.theme.canvasBackground,
      "+append",
      row,
    ]);
    return row;
  }

  private secondImage(pairImages: string[], index: number): string {
    return pairImages.at(index + 1) ?? this.firstImage(pairImages, index);
  }

  private firstImage(pairImages: string[], index: number): string {
    const image = pairImages.at(index);
    if (image === undefined) {
      throw new Error(`Contact sheet image is missing at index ${index}`);
    }
    return image;
  }
}
