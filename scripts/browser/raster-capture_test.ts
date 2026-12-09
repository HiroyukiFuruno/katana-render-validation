import { expect, test } from "bun:test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { PlaywrightLoader } from "./browser";
import { DiagramTheme } from "../reference-score/diagram_theme";
import { prepareStrictSvgCapture, rasterCaptureHtml, resizeSvgCapture } from "./raster-capture";

test("shared resize captures the original viewBox dimensions", async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "validation-raster-capture-"));
  const { chromium } = await new PlaywrightLoader().load();
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1520, height: 845 }, deviceScaleFactor: 1 });
    try {
      await page.setContent(rasterCaptureHtml(DiagramTheme.parse("dark")), { waitUntil: "load" });
      await page.evaluate((svg) => {
        const diagram = document.getElementById("diagram");
        if (diagram === null) throw new Error("Missing diagram container");
        diagram.innerHTML = svg;
      }, '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40"><rect width="80" height="40"/></svg>');
      await resizeSvgCapture(page, false, "officialFallback");
      const size = await page.evaluate(() => {
        const capture = document.getElementById("capture");
        if (capture === null) throw new Error("Missing capture container");
        return { width: capture.clientWidth, height: capture.clientHeight };
      });
      expect(size).toEqual({ width: 104, height: 64 });
      const output = path.join(root, "capture.png");
      await page.locator("#capture").screenshot({ path: output, omitBackground: false });
      expect(fs.statSync(output).size).toBeGreaterThan(0);
    } finally {
      await page.close();
    }
  } finally {
    await browser.close();
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("strict capture requires one SVG root and resizes the actual viewport", async () => {
  const { chromium } = await new PlaywrightLoader().load();
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1520, height: 845 }, deviceScaleFactor: 1 });
    try {
      await page.setContent(rasterCaptureHtml(DiagramTheme.parse("dark")), { waitUntil: "load" });
      const svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40"><rect width="80" height="40"/></svg>';
      await expect(prepareStrictSvgCapture(page, svg + svg)).rejects.toThrow(
        "Strict SVG input must parse to exactly one SVG root",
      );
      await expect(prepareStrictSvgCapture(page, svg.replace("80 40", "0 40"))).rejects.toThrow(
        "SVG viewBox is invalid",
      );
      expect(await prepareStrictSvgCapture(page, svg)).toEqual({ width: 104, height: 64 });
      expect(await page.evaluate(() => ({ width: innerWidth, height: innerHeight }))).toEqual({
        width: 104,
        height: 64,
      });
    } finally {
      await page.close();
    }
  } finally {
    await browser.close();
  }
});
