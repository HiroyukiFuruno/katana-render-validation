import fs from "node:fs";
import path from "node:path";
import { PlaywrightLoader } from "../browser/browser";
import type { BrowserHandle, FontReadyDocument, PageHandle } from "../browser/browser-types";
import { SvgSourceFonts } from "../browser/svg-rasterize-fonts";
import { SvgRasterizeInput } from "../browser/svg-rasterize-input";
import { DiagramTheme } from "../reference-score/diagram_theme";
import { SvgCaptureSizer, SvgExternalImages } from "./rasterize-svg-dir-capture";
import type { CliParsedOptions } from "./rasterize-svg-dir-cli";
import { SvgFixtureRepository } from "./rasterize-svg-dir-repository";

export class SvgBrowserRasterizer {
  private browser: BrowserHandle | null = null;
  private theme: DiagramTheme;

  constructor(private options: CliParsedOptions) {
    this.theme = DiagramTheme.parse(options.theme);
  }

  async run() {
    this.prepareOutputDir();
    await this.start();
    try {
      await this.rasterizeAll(new SvgFixtureRepository(this.options.inputDir));
    } finally {
      await this.stop();
    }
  }

  private prepareOutputDir() {
    fs.mkdirSync(path.dirname(this.options.outputDir), { recursive: true });
    fs.mkdirSync(this.options.outputDir);
  }

  private async start() {
    const { chromium } = await new PlaywrightLoader().load();
    this.browser = await chromium.launch({ headless: true });
  }

  private async stop() {
    await this.browser?.close();
  }

  private async rasterizeAll(repository: SvgFixtureRepository) {
    for (const fileName of repository.list()) {
      const svg = repository.read(fileName);
      const input = new SvgRasterizeInput(svg);
      if (!input.shouldRasterize()) {
        console.log(`skipped ${fileName}`);
        continue;
      }
      await this.rasterize(fileName, input.browserInnerHtml());
    }
  }

  private async rasterize(fileName: string, svg: string) {
    const page = await this.currentBrowser().newPage({
      viewport: { width: 1520, height: 845 },
      deviceScaleFactor: 1,
    });
    try {
      await page.setContent(this.baseHtml(), { waitUntil: "load" });
      await this.capture(page, fileName, svg);
      console.log(`rasterized ${fileName}`);
    } finally {
      await page.close();
    }
  }

  private async capture(page: PageHandle, fileName: string, svg: string) {
    await this.installSourceFonts(page, svg);
    await page.evaluate(
      (input) => {
        const diagramElement = document.getElementById("diagram") as HTMLElement;
        diagramElement.innerHTML = input.svg;
      },
      { svg },
    );
    await SvgCaptureSizer.resize(page);
    await SvgExternalImages.waitUntilReady(page);
    await page.evaluate(() => (document as FontReadyDocument).fonts.ready);
    await page.locator("#capture").screenshot({
      path: path.join(this.options.outputDir, fileName.replace(/\.svg$/, ".png")),
      omitBackground: false,
    });
  }

  private installSourceFonts(page: PageHandle, svg: string): Promise<void> {
    return page.evaluate(async (urls) => {
      await Promise.all(
        urls.map(
          (url) =>
            new Promise<void>((resolve) => {
              const link = document.createElement("link");
              link.rel = "stylesheet";
              link.href = url;
              link.addEventListener("load", () => resolve(), { once: true });
              link.addEventListener("error", () => resolve(), { once: true });
              document.head.appendChild(link);
            }),
        ),
      );
    }, SvgSourceFonts.urls(svg));
  }

  private currentBrowser(): BrowserHandle {
    if (this.browser === null) {
      throw new Error("Browser rasterizer is not started");
    }
    return this.browser;
  }

  private baseHtml() {
    return `<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;background:${this.theme.canvasBackground};color:${this.theme.text};color-scheme:${this.theme.colorScheme()};font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
#capture{display:flex;align-items:center;justify-content:center;overflow:hidden;padding:12px;box-sizing:border-box;background:${this.theme.canvasBackground}}
#diagram{max-width:100%;max-height:100%;display:flex;align-items:center;justify-content:center}
#diagram svg{max-width:100%;max-height:100%}
</style></head><body><div id="capture"><div id="diagram"></div></div></body></html>`;
  }
}
