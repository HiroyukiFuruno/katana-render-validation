import { expect, test } from "bun:test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { MagickOps as CandidateMagickOps } from "./reference_image_ops";
import { CropRect as CandidateCropRect } from "./reference_compare_options";
import { ReferenceCompareReport as CandidateReport } from "./reference_report";
import { ReferenceScorer } from "./reference_score";

const baseline = process.env.KRR_REFERENCE_SCORE_BASELINE;
if (!baseline) throw new Error("KRR_REFERENCE_SCORE_BASELINE must point to the pinned KRR checkout");

const original = (name: string) =>
  pathToFileURL(path.join(baseline, "scripts", "mermaid", name)).href;
const { MagickOps: LegacyMagickOps } = await import(original("reference_image_ops.ts"));
const { CropRect: LegacyCropRect } = await import(original("reference_compare_options.ts"));
const { ReferenceCompareReport: LegacyReport } = await import(original("reference_report.ts"));

const SVG = `<svg xmlns="http://www.w3.org/2000/svg" width="160" height="120" viewBox="0 0 160 120"><rect width="160" height="120" fill="#1e1e1e"/><rect x="20" y="20" width="120" height="80" fill="#2d2d2d" stroke="#e0e0e0" stroke-width="4"/><circle cx="80" cy="60" r="18" fill="#888888"/></svg>`;

function metrics(magick: { compareNormalizedError(metric: string, left: string, right: string): number }, pair: {
  officialCanvasPath: string;
  katanaCanvasPath: string;
  officialContentPath: string;
  katanaContentPath: string;
}): number[] {
  return [
    ["RMSE", pair.officialCanvasPath, pair.katanaCanvasPath],
    ["MAE", pair.officialCanvasPath, pair.katanaCanvasPath],
    ["RMSE", pair.officialContentPath, pair.katanaContentPath],
    ["MAE", pair.officialContentPath, pair.katanaContentPath],
  ].map(([metric, left, right]) => 100 * (1 - magick.compareNormalizedError(metric, left, right)));
}

function pair(root: string) {
  const officialPath = path.join(root, "official.svg");
  const katanaPath = path.join(root, "katana.svg");
  fs.writeFileSync(officialPath, SVG, "utf8");
  fs.writeFileSync(katanaPath, SVG.replace('r="18"', 'r="22"'), "utf8");
  return { slug: "01-parity", officialPath, katanaPath, officialSvgPath: officialPath, katanaSvgPath: katanaPath };
}

function candidateImageOps(root: string, crop: string | null) {
  const cropRect = crop === null ? null : new CandidateCropRect(12, 8, 136, 104);
  const candidate = new CandidateMagickOps(path.join(root, "candidate"), cropRect, "dark");
  candidate.prepare();
  return candidate;
}

function imageScorer(candidate: CandidateMagickOps) {
  return new ReferenceScorer(candidate, {
    thresholdFor: (slug) => ({ slug, minScore: 100, reason: "" }),
  }, () => true);
}

for (const crop of [null, "partial-crop"]) {
  test(`reference image ops preserves legacy output and four metrics (${crop ?? "no-crop"})`, () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "reference-score-parity-"));
    try {
      const input = pair(root);
      const legacyOutput = path.join(root, "legacy");
      const legacy = new LegacyMagickOps(legacyOutput, crop === null ? null : new LegacyCropRect(12, 8, 136, 104), "dark");
      const candidate = candidateImageOps(root, crop);
      legacy.prepare();
      const legacyPair = legacy.renderPair(input);
      const candidatePair = candidate.renderPair(input);
      expect(legacy.imageSize(legacyPair.officialCanvasPath)).toEqual(candidate.imageSize(candidatePair.officialCanvasPath));
      expect(legacy.imageSize(legacyPair.katanaCanvasPath)).toEqual(candidate.imageSize(candidatePair.katanaCanvasPath));
      expect(legacy.imageSize(legacyPair.officialContentPath)).toEqual(candidate.imageSize(candidatePair.officialContentPath));
      expect(legacy.imageSize(legacyPair.katanaContentPath)).toEqual(candidate.imageSize(candidatePair.katanaContentPath));
      const legacyMetrics = metrics(legacy, legacyPair);
      const scorer = imageScorer(candidate);
      const [score] = scorer.score([candidatePair]);
      expect(legacyMetrics.every((value) => value < 100)).toBe(true);
      expect([
        score.canvasRmseScore, score.canvasMaeScore, score.contentRmseScore, score.contentMaeScore,
      ]).toEqual(legacyMetrics);
      expect(score.score).toBe(Math.min(...legacyMetrics));
      expect(score.passed).toBe(false);
    } finally {
      fs.rmSync(root, { recursive: true, force: true });
    }
  });

  test(`reference image ops rejects missing paint evidence (${crop ?? "no-crop"})`, () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "reference-score-paint-evidence-"));
    try {
      const candidate = candidateImageOps(root, crop);
      const candidatePair = candidate.renderPair(pair(root));
      expect(() => imageScorer(candidate).score([candidatePair], new Map(), true)).toThrow(
        "Paint-projected reference evidence is required for 01-parity",
      );
    } finally {
      fs.rmSync(root, { recursive: true, force: true });
    }
  });
}

test("reference report preserves legacy JSON and Markdown output", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "reference-report-parity-"));
  try {
    const pairValue = { slug: "01-parity", officialPath: "official.svg", katanaPath: "katana.svg", officialSvgPath: "official.svg", katanaSvgPath: "katana.svg" };
    const scores = [{ slug: "01-parity", score: 100, scoreSemantics: "rgb-v1", rgbScore: 100, minScore: 99, canvasRmseScore: 100, canvasMaeScore: 100, contentRmseScore: 100, contentMaeScore: 100, passed: true, exceptionReason: "" }];
    const legacyDir = path.join(root, "legacy");
    const candidateDir = path.join(root, "candidate");
    fs.mkdirSync(path.join(legacyDir, "pairs"), { recursive: true });
    fs.mkdirSync(path.join(candidateDir, "pairs"), { recursive: true });
    new LegacyReport(legacyDir).write([pairValue], scores, path.join(legacyDir, "pairs", "01-parity.png"));
    new CandidateReport(candidateDir).write([pairValue], scores, path.join(candidateDir, "pairs", "01-parity.png"));
    expect(fs.readFileSync(path.join(legacyDir, "scores.json"), "utf8")).toBe(fs.readFileSync(path.join(candidateDir, "scores.json"), "utf8"));
    expect(fs.readFileSync(path.join(legacyDir, "README.md"), "utf8")).toBe(fs.readFileSync(path.join(candidateDir, "README.md"), "utf8"));
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});
