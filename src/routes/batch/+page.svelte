<script lang="ts">
  import { uploadCsv } from '$lib/api';

  let loading = $state(false);
  let error = $state<string | null>(null);
  let successMessage = $state<string | null>(null);
  let dragOver = $state(false);
  let fileInput: HTMLInputElement | null = $state(null);

  function countRows(text: string): number {
    const lines = text.split(/\r?\n/).filter((l) => l.trim().length > 0);
    // Subtract header row if present.
    return Math.max(0, lines.length - 1);
  }

  async function processFile(file: File) {
    if (!file) return;

    loading = true;
    error = null;
    successMessage = null;

    try {
      // `uploadCsv` resolves via `response.blob()`, so the body is fully
      // buffered before we build the object URL — no premature-read race.
      const blob = await uploadCsv(file);

      // Trigger automatic download of the results CSV.
      // The anchor must be in the DOM before `click()` and the object URL
      // must outlive the click; revoking synchronously in the same tick can
      // drop the download in some browsers (GitHub issue #5).
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'results.csv';
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);

      const text = await blob.text();
      const rows = countRows(text);
      successMessage = `✓ ${rows} ${rows === 1 ? 'row' : 'rows'} processed`;
    } catch (e) {
      error = e instanceof Error ? e.message : 'Upload failed';
    } finally {
      loading = false;
      if (fileInput) fileInput.value = '';
    }
  }

  function handleDrop(event: DragEvent) {
    event.preventDefault();
    dragOver = false;
    const file = event.dataTransfer?.files?.[0];
    if (file) processFile(file);
  }

  function handleSelect(event: Event) {
    const target = event.target as HTMLInputElement;
    const file = target.files?.[0];
    if (file) processFile(file);
  }

  function openPicker() {
    fileInput?.click();
  }
</script>

<div class="space-y-6">
  <div>
    <h1 class="text-2xl font-semibold text-gray-900">Batch Upload</h1>
    <p class="mt-1 text-sm text-gray-500">
      Upload a CSV of nominals to map them in bulk and download the results.
    </p>
  </div>

  {#if error}
    <div class="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-700">
      {error}
    </div>
  {/if}

  {#if successMessage}
    <div class="rounded border border-green-200 bg-green-50 p-3 text-sm text-green-700">
      {successMessage}
    </div>
  {/if}

  <div class="rounded-xl border border-gray-200 bg-white p-6 shadow-sm">
    <input
      bind:this={fileInput}
      type="file"
      accept=".csv,text/csv"
      class="hidden"
      onchange={handleSelect}
    />

    <button
      type="button"
      onclick={openPicker}
      ondragover={(e) => {
        e.preventDefault();
        dragOver = true;
      }}
      ondragleave={() => (dragOver = false)}
      ondrop={handleDrop}
      disabled={loading}
      class="flex w-full flex-col items-center justify-center gap-3 rounded-lg border-2 border-dashed p-12 text-center transition-colors {dragOver
        ? 'border-indigo-400 bg-indigo-50'
        : 'border-gray-300 bg-gray-50 hover:border-gray-400'} disabled:cursor-not-allowed"
    >
      {#if loading}
        <svg class="h-8 w-8 animate-spin text-indigo-600" viewBox="0 0 24 24" fill="none">
          <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
          <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z"></path>
        </svg>
        <p class="text-sm font-medium text-gray-700">Processing…</p>
      {:else}
        <svg class="h-10 w-10 text-gray-400" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <path stroke-linecap="round" stroke-linejoin="round" d="M3 16.5v2.25A2.25 2.25 0 005.25 21h13.5A2.25 2.25 0 0021 18.75V16.5m-13.5-9L12 3m0 0l4.5 4.5M12 3v13.5" />
        </svg>
        <p class="text-sm font-medium text-gray-700">Drop CSV here or click to browse</p>
        <p class="text-xs text-gray-500">CSV files only</p>
      {/if}
    </button>

    <div class="mt-4 rounded bg-gray-50 p-3 text-xs text-gray-600">
      <p class="font-medium text-gray-700">Expected columns:</p>
      <ul class="mt-1 list-inside list-disc space-y-0.5">
        <li><code class="font-mono">nominal</code> (required)</li>
        <li><code class="font-mono">description</code> (optional)</li>
        <li><code class="font-mono">dept_desc</code> (optional)</li>
      </ul>
    </div>
  </div>
</div>
