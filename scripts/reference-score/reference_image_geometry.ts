import type { ImageSize } from "./reference_image_metrics";
import type { GeometryImageComparison } from "./reference_image_types";

export function parseTrimGeometry(value: string): {
  x: number;
  y: number;
  width: number;
  height: number;
} {
  const match = value.trim().match(/^(\d+)x(\d+)([+-]\d+)([+-]\d+)$/);
  if (match === null) throw new Error(`ImageMagick foreground bounds are invalid: ${value}`);
  const [, width, height, x, y] = match;
  const result = { width: Number(width), height: Number(height), x: Number(x), y: Number(y) };
  if (Object.values(result).some((part) => !Number.isSafeInteger(part) || part < 0)) {
    throw new Error(`ImageMagick foreground bounds are outside the image: ${value}`);
  }
  return result;
}

export function unionBounds(
  bounds: Array<{ x: number; y: number; width: number; height: number }>,
  image: ImageSize,
): GeometryImageComparison["roi"] {
  const x = Math.min(...bounds.map((bound) => bound.x)),
    y = Math.min(...bounds.map((bound) => bound.y)),
    right = Math.max(...bounds.map((bound) => bound.x + bound.width)),
    bottom = Math.max(...bounds.map((bound) => bound.y + bound.height));
  if (right > image.width || bottom > image.height || right <= x || bottom <= y) {
    throw new Error("Neutral geometry foreground union is invalid");
  }
  return { x, y, width: right - x, height: bottom - y };
}
