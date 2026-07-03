<script lang="ts">
  import '../app.css';
  import { page } from '$app/stores';

  let { children } = $props();

  const links = [
    { href: '/', label: 'Map' },
    { href: '/batch', label: 'Batch' },
    { href: '/queue', label: 'Queue' }
  ];

  let pathname = $derived($page.url.pathname);

  function isActive(href: string): boolean {
    if (href === '/') return pathname === '/';
    return pathname.startsWith(href);
  }
</script>

<div class="min-h-screen bg-gray-50">
  <nav class="border-b border-gray-200 bg-white">
    <div class="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
      <a href="/" class="text-lg font-bold text-indigo-600">GL → USALI Mapper</a>
      <div class="flex items-center gap-1">
        {#each links as link (link.href)}
          <a
            href={link.href}
            class="rounded-md px-3 py-2 text-sm font-medium transition-colors {isActive(link.href)
              ? 'bg-indigo-50 text-indigo-700'
              : 'text-gray-600 hover:bg-gray-100 hover:text-gray-900'}"
          >
            {link.label}
          </a>
        {/each}
      </div>
    </div>
  </nav>

  <main class="mx-auto max-w-7xl px-6 py-8">
    {@render children()}
  </main>
</div>
