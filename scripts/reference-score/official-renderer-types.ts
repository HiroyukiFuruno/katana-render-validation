export interface MermaidSvgStages {
  diagramType: string;
  rawSvg: string;
  restoredSvg: string;
  normalizedSvg: string;
  originalSource: string;
  preprocessedSource: string;
  renderSource: string;
  replacements: unknown[];
  mermaidVersion: string | null;
}
