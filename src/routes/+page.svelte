<script lang="ts">
  import { mapNominal } from '$lib/api';
  import type { MappingResult } from '$lib/types';
  import {
    confidencePct,
    confidenceLabel,
    confidencePillClasses
  } from '$lib/confidence';

  let nominal = $state('');
  let description = $state('');
  let department = $state('');

  let loading = $state(false);
  let error = $state<string | null>(null);
  let result = $state<MappingResult | null>(null);

  let canSubmit = $derived(nominal.trim().length > 0 && !loading);

  async function handleSubmit(event: SubmitEvent) {
    event.preventDefault();
    if (!canSubmit) return;

    loading = true;
    error = null;
    result = null;

    try {
      result = await mapNominal(
        nominal.trim(),
        description.trim() || null,
        department.trim() || null
      );
    } catch (e) {
      error = e instanceof Error ? e.message : 'Something went wrong';
    } finally {
      loading = false;
    }
  }

  function reset() {
    nominal = '';
    description = '';
    department = '';
    result = null;
    error = null;
  }
</script>

<div class="space-y-6">
  <div>
    <h1 class="text-2xl font-semibold text-gray-900">Map GL Account</h1>
    <p class="mt-1 text-sm text-gray-500">
      Enter a GL account nominal to get a predicted USALI 12 code.
    </p>
  </div>

  {#if error}
    <div class="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-700">
      {error}
    </div>
  {/if}

  {#if !result}
    <form
      onsubmit={handleSubmit}
      class="space-y-5 rounded-xl border border-gray-200 bg-white p-6 shadow-sm"
    >
      <div>
        <label for="nominal" class="block text-sm font-medium text-gray-700">
          Nominal <span class="text-red-500">*</span>
        </label>
        <input
          id="nominal"
          bind:value={nominal}
          type="text"
          placeholder="e.g. 11-40109-1110"
          required
          class="mt-1 block w-full rounded-md border border-gray-300 px-3 py-2 text-sm shadow-sm focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
        />
      </div>

      <div>
        <label for="description" class="block text-sm font-medium text-gray-700">
          Description <span class="text-gray-400">(optional)</span>
        </label>
        <input
          id="description"
          bind:value={description}
          type="text"
          placeholder="e.g. Room revenue - transient"
          class="mt-1 block w-full rounded-md border border-gray-300 px-3 py-2 text-sm shadow-sm focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
        />
      </div>

      <div>
        <label for="department" class="block text-sm font-medium text-gray-700">
          Department <span class="text-gray-400">(optional)</span>
        </label>
        <input
          id="department"
          bind:value={department}
          type="text"
          placeholder="e.g. Rooms"
          class="mt-1 block w-full rounded-md border border-gray-300 px-3 py-2 text-sm shadow-sm focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
        />
      </div>

      <button
        type="submit"
        disabled={!canSubmit}
        class="inline-flex items-center gap-2 rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
      >
        {#if loading}
          <svg class="h-4 w-4 animate-spin" viewBox="0 0 24 24" fill="none">
            <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
            <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z"></path>
          </svg>
          Mapping…
        {:else}
          Map Account
        {/if}
      </button>
    </form>
  {:else}
    <div class="space-y-5 rounded-xl border border-gray-200 bg-white p-6 shadow-sm">
      <div class="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p class="text-sm text-gray-500">Nominal {result.nominal}</p>
          <h2 class="mt-1 text-3xl font-bold tracking-tight text-gray-900">
            {result.code}
          </h2>
          <p class="mt-1 text-lg text-gray-700">{result.description}</p>
        </div>
        <span
          class="inline-flex items-center rounded-full px-3 py-1 text-sm font-medium {confidencePillClasses(
            result.confidence
          )}"
        >
          {confidencePct(result.confidence)}% — {confidenceLabel(result.confidence)}
        </span>
      </div>

      <div>
        {#if result.auto_accepted}
          <span class="inline-flex items-center gap-1.5 text-sm font-medium text-green-700">
            <svg class="h-4 w-4" viewBox="0 0 20 20" fill="currentColor">
              <path fill-rule="evenodd" d="M16.704 5.29a1 1 0 010 1.42l-7.5 7.5a1 1 0 01-1.42 0l-3.5-3.5a1 1 0 111.42-1.42l2.79 2.79 6.79-6.79a1 1 0 011.42 0z" clip-rule="evenodd" />
            </svg>
            Auto-accepted
          </span>
        {:else}
          <span class="inline-flex items-center gap-1.5 text-sm font-medium text-yellow-700">
            <svg class="h-4 w-4" viewBox="0 0 20 20" fill="currentColor">
              <path fill-rule="evenodd" d="M8.257 3.1c.765-1.36 2.72-1.36 3.486 0l5.58 9.92c.75 1.334-.213 2.98-1.742 2.98H4.42c-1.53 0-2.493-1.646-1.743-2.98l5.58-9.92zM10 6a1 1 0 00-1 1v3a1 1 0 002 0V7a1 1 0 00-1-1zm0 8a1 1 0 100-2 1 1 0 000 2z" clip-rule="evenodd" />
            </svg>
            Needs review
          </span>
        {/if}
      </div>

      <div>
        <p class="mb-1 text-sm font-medium text-gray-700">Reasoning</p>
        <div class="rounded bg-gray-50 p-3 text-sm text-gray-600">
          {result.reasoning}
        </div>
      </div>

      <button
        type="button"
        onclick={reset}
        class="rounded-md border border-gray-300 bg-white px-4 py-2 text-sm font-medium text-gray-700 shadow-sm transition-colors hover:bg-gray-50"
      >
        Map another
      </button>
    </div>
  {/if}
</div>
