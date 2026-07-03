export interface MappingResult {
  nominal: string;
  code: string;
  description: string;
  confidence: number;
  reasoning: string;
  auto_accepted: boolean;
  source_description: string | null;
  dept_desc: string | null;
}

export interface QueueItem {
  nominal: string;
  code: string;
  description: string;
  usali_path?: string;
  confidence: number;
  reasoning: string;
  source_description: string | null;
  dept_desc: string | null;
}
