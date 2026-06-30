export type ConfidenceLevel = 'high' | 'medium' | 'low';

export function confidencePct(confidence: number): number {
  // Accept either a 0-1 fraction or an already-scaled 0-100 value.
  const value = confidence <= 1 ? confidence * 100 : confidence;
  return Math.round(value);
}

export function confidenceLevel(confidence: number): ConfidenceLevel {
  const pct = confidencePct(confidence);
  if (pct >= 85) return 'high';
  if (pct >= 70) return 'medium';
  return 'low';
}

export function confidenceLabel(confidence: number): string {
  const level = confidenceLevel(confidence);
  if (level === 'high') return 'High confidence';
  if (level === 'medium') return 'Medium confidence';
  return 'Low confidence';
}

export function confidencePillClasses(confidence: number): string {
  const level = confidenceLevel(confidence);
  if (level === 'high') return 'bg-green-100 text-green-800';
  if (level === 'medium') return 'bg-yellow-100 text-yellow-800';
  return 'bg-red-100 text-red-800';
}

export function confidenceBarClasses(confidence: number): string {
  const level = confidenceLevel(confidence);
  if (level === 'high') return 'bg-green-500';
  if (level === 'medium') return 'bg-yellow-500';
  return 'bg-red-500';
}
