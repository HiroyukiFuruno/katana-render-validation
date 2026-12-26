import type { PageHandle } from "../browser/browser-types";

const SvgCaptureSizer = {
  resize(page: PageHandle): Promise<void> {
    return page.evaluate(() => {
      const svgElement = document.querySelector("#diagram svg") as SVGSVGElement;
      const viewBox = String(svgElement.getAttribute("viewBox"))
        .split(/\s+/)
        .map((value) => Number(value));
      const dimensionAt = (values: number[], index: number): number => {
        const value = values.at(index);
        if (value === undefined || !Number.isFinite(value)) {
          throw new Error("SVG viewBox is invalid");
        }
        return value;
      };
      const width = Math.ceil(dimensionAt(viewBox, 2));
      const height = Math.ceil(dimensionAt(viewBox, 3));
      svgElement.setAttribute("width", String(width));
      svgElement.setAttribute("height", String(height));
      svgElement.style.maxWidth = `${width}px`;
      const capture = document.getElementById("capture") as HTMLElement;
      capture.style.width = `${width + 24}px`;
      capture.style.height = `${height + 24}px`;
    });
  },
};

const SvgExternalImages = {
  waitUntilReady(page: PageHandle): Promise<void> {
    return page.evaluate(async () => {
      const xlinkNamespace = "http://www.w3.org/1999/xlink";
      const urls = Array.from(document.querySelectorAll("#diagram image"))
        .map(
          (image) =>
            image.getAttribute("href") ??
            image.getAttributeNS(xlinkNamespace, "href") ??
            image.getAttribute("xlink:href"),
        )
        .filter((url): url is string => url !== null && url.length > 0);
      await Promise.all(
        [...new Set(urls)].map(
          (url) =>
            new Promise<void>((resolve) => {
              const image = new Image();
              image.addEventListener("load", () => resolve(), { once: true });
              image.addEventListener("error", () => resolve(), { once: true });
              image.src = url;
            }),
        ),
      );
      await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
    });
  },
};

export { SvgCaptureSizer, SvgExternalImages };
