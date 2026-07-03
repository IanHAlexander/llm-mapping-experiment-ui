import type { MappingResult, QueueItem } from './types';

async function readError(res: Response): Promise<string> {
  try {
    const data = await res.json();
    if (data && typeof data.detail === 'string') return data.detail;
    if (data && data.detail) return JSON.stringify(data.detail);
    return `Request failed with status ${res.status}`;
  } catch {
    return `Request failed with status ${res.status}`;
  }
}

export async function mapNominal(
  nominal: string,
  description: string | null,
  dept_desc: string | null
): Promise<MappingResult> {
  const res = await fetch('/api/map', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ nominal, description, dept_desc })
  });
  if (!res.ok) throw new Error(await readError(res));
  return res.json();
}

export async function uploadCsv(file: File): Promise<Blob> {
  const formData = new FormData();
  formData.append('file', file);
  const res = await fetch('/api/map/upload', {
    method: 'POST',
    body: formData
  });
  if (!res.ok) throw new Error(await readError(res));
  return res.blob();
}

export async function getQueue(): Promise<{ items: QueueItem[] }> {
  const res = await fetch('/api/queue');
  if (!res.ok) throw new Error(await readError(res));
  return res.json();
}

export async function clearQueue(): Promise<{ success: boolean }> {
  const res = await fetch('/api/queue', { method: 'DELETE' });
  if (!res.ok) throw new Error(await readError(res));
  return res.json();
}

export async function resolveQueueItem(
  nominal: string,
  correct_code: string
): Promise<{ success: boolean }> {
  const res = await fetch('/api/queue/resolve', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ nominal, correct_code })
  });
  if (!res.ok) throw new Error(await readError(res));
  return res.json();
}
