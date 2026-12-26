import type { ReferencePair } from "./reference_pair";

export interface NormalizedPair {
  pair: ReferencePair;
  officialCanvasPath: string;
  katanaCanvasPath: string;
  officialContentPath: string;
  katanaContentPath: string;
  pairImagePath: string;
}

export interface GeometryImageComparison {
  fullCanvasScore: number;
  foregroundUnionScore: number;
  roi: { x: number; y: number; width: number; height: number };
  width: number;
  height: number;
}

export interface RgbChannelEdgeSupportComparison extends GeometryImageComparison {
  policy: "rgb-channel-edge-support-v1";
  score: number;
}

export interface PaintProjectedImageComparison {
  fullCanvasRmseScore: number;
  fullCanvasMaeScore: number;
  contentRmseScore: number;
  contentMaeScore: number;
  score: number;
  roi: { x: number; y: number; width: number; height: number };
  width: number;
  height: number;
}
