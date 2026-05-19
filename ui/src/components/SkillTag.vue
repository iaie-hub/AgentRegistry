<script setup lang="ts">
defineProps<{
  tag: string
}>()
</script>

<template>
  <span
    class="inline-flex items-center rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600 ring-1 ring-inset ring-slate-200 transition-colors duration-200 hover:bg-slate-200"
  >
    {{ tag }}
  </span>
</template>
