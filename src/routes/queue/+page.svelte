<script lang="ts">
  import { onMount } from 'svelte';
  import { getQueue, resolveQueueItem, clearQueue } from '$lib/api';
  import type { QueueItem } from '$lib/types';
  import {
    confidencePct,
    confidenceBarClasses,
    confidencePillClasses
  } from '$lib/confidence';

  let items = $state<QueueItem[]>([]);
  let loading = $state(true);
  let error = $state<string | null>(null);

  // Per-nominal local input state and busy flags.
  let corrections = $state<Record<string, string>>({});
  let resolving = $state<Record<string, boolean>>({});
  let clearing = $state(false);

  onMount(loadQueue);

  async function loadQueue() {
    loading = true;
    error = null;
    try {
      const data = await getQueue();
      items = data.items;
      corrections = {};
      for (const item of items) {
        corrections[item.nominal] = item.code;
      }
    } catch (e) {
      error = e instanceof Error ? e.message : 'Failed to load queue';
    } finally {
      loading = false;
    }
  }

  async function resolve(item: QueueItem) {
    const correctCode = (corrections[item.nominal] ?? '').trim();
    if (!correctCode) {
      error = 'Please enter a code before resolving.';
      return;
    }

    resolving[item.nominal] = true;
    error = null;

    // Optimistically remove from the list.
    const snapshot = items;
    items = items.filter((i) => i.nominal !== item.nominal);

    try {
      const res = await resolveQueueItem(item.nominal, correctCode);
      if (!res.success) {
        throw new Error('Server rejected the resolution.');
      }
    } catch (e) {
      // Roll back on failure.
      items = snapshot;
      error = e instanceof Error ? e.message : 'Failed to resolve item';
    } finally {
      delete resolving[item.nominal];
    }
  }

  async function handleClear() {
    if (!confirm(`Clear all ${items.length} pending items? This cannot be undone.`)) return;
    clearing = true;
    error = null;
    try {
      await clearQueue();
      items = [];
      corrections = {};
    } catch (e) {
      error = e instanceof Error ? e.message : 'Failed to clear queue';
    } finally {
      clearing = false;
    }
  }
</script>

<div class="space-y-6">
  <div class="flex items-start justify-between gap-4">
    <div>
      <h1 class="text-2xl font-semibold text-gray-900">Review Queue</h1>
      <p class="mt-1 text-sm text-gray-500">
        Low-confidence predictions awaiting human review.
      </p>
    </div>
    {#if items.length > 0}
      <button
        type="button"
        onclick={handleClear}
        disabled={clearing}
        class="rounded-md border border-red-300 bg-white px-3 py-2 text-sm font-medium text-red-600 shadow-sm transition-colors hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-50"
      >
        {clearing ? 'Clearing…' : 'Clear queue'}
      </button>
    {/if}
  </div>

  {#if error}
    <div class="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-700">
      {error}
    </div>
  {/if}

  {#if loading}
    <div class="flex items-center justify-center rounded-xl border border-gray-200 bg-white p-12 shadow-sm">
      <svg class="h-6 w-6 animate-spin text-indigo-600" viewBox="0 0 24 24" fill="none">
        <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
        <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z"></path>
      </svg>
    </div>
  {:else if items.length === 0}
    <div class="rounded-xl border border-gray-200 bg-white p-16 text-center shadow-sm">
      <p class="text-lg font-medium text-gray-700">No items pending review 🎉</p>
      <p class="mt-1 text-sm text-gray-500">Everything has been mapped or resolved.</p>
    </div>
  {:else}
    <div class="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
      <div class="overflow-x-auto">
        <table class="min-w-full divide-y divide-gray-200 text-sm">
          <thead class="bg-gray-50">
            <tr class="text-left text-xs font-medium uppercase tracking-wide text-gray-500">
              <th class="px-4 py-3">Nominal</th>
              <th class="px-4 py-3">Description</th>
              <th class="px-4 py-3">Dept</th>
              <th class="px-4 py-3">Predicted Code</th>
              <th class="px-4 py-3">USALI Path</th>
              <th class="px-4 py-3 w-40">Confidence</th>
              <th class="px-4 py-3">Correct Code</th>
              <th class="px-4 py-3"></th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gray-200">
            <!-- Composite key (nominal + index) guarantees uniqueness even if the
                 backend ever returns duplicate nominals, avoiding Svelte's fatal
                 `each_key_duplicate` error that previously blocked the whole table. -->
            {#each items as item, index (`${item.nominal}::${index}`)}
              <tr class="align-top">
                <td class="px-4 py-3 font-mono text-gray-900">{item.nominal}</td>
                <td class="px-4 py-3 text-gray-700">
                  {item.source_description ?? '—'}
                </td>
                <td class="px-4 py-3 text-gray-700">{item.dept_desc ?? '—'}</td>
                <td class="px-4 py-3 font-mono font-medium text-gray-900">{item.code}</td>
                <td class="px-4 py-3 text-gray-700">{item.usali_path ?? item.description}</td>
                <td class="px-4 py-3">
                  <div class="flex items-center gap-2">
                    <div class="h-2 w-20 overflow-hidden rounded-full bg-gray-200">
                      <div
                        class="h-full rounded-full {confidenceBarClasses(item.confidence)}"
                        style="width: {confidencePct(item.confidence)}%"
                      ></div>
                    </div>
                    <span
                      class="rounded-full px-2 py-0.5 text-xs font-medium {confidencePillClasses(
                        item.confidence
                      )}"
                    >
                      {confidencePct(item.confidence)}%
                    </span>
                  </div>
                </td>
                <td class="px-4 py-3">
                  <input
                    type="text"
                    bind:value={corrections[item.nominal]}
                    placeholder="USALI code"
                    class="w-32 rounded-md border border-gray-300 px-2 py-1.5 text-sm font-mono shadow-sm focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                  />
                </td>
                <td class="px-4 py-3">
                  <button
                    type="button"
                    onclick={() => resolve(item)}
                    disabled={resolving[item.nominal]}
                    class="rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white shadow-sm transition-colors hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {resolving[item.nominal] ? 'Resolving…' : 'Resolve'}
                  </button>
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    </div>
  {/if}
</div>
