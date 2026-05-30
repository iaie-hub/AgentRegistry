<script setup lang="ts">
import { defineProps, defineEmits } from 'vue'

defineProps<{
  isOpen: boolean
  title: string
  message: string
}>()

const emit = defineEmits<{
  (e: 'confirm'): void
  (e: 'cancel'): void
}>()
</script>

<template>
  <div 
    v-if="isOpen" 
    class="fixed inset-0 z-[100] flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm transition-all duration-300"
    @click.self="emit('cancel')"
  >
    <div 
      class="bg-white rounded-2xl border border-slate-200 shadow-2xl max-w-sm w-full p-6 text-center transform scale-100 flex flex-col items-center justify-center relative overflow-hidden transition-all duration-300 animate-in fade-in zoom-in-95 duration-200"
    >
      <!-- Circle Exclamation Warning Icon -->
      <div class="h-12 w-12 rounded-full bg-amber-50 border border-amber-100 text-amber-500 flex items-center justify-center mb-4 shrink-0">
        <svg xmlns="http://www.w3.org/2000/svg" class="h-6 w-6" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
          <path stroke-linecap="round" stroke-linejoin="round" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
        </svg>
      </div>

      <h3 class="text-lg font-bold text-slate-900">{{ title }}</h3>
      <p class="text-sm text-slate-600 mt-2 leading-relaxed break-words whitespace-pre-wrap">{{ message }}</p>

      <!-- Actions -->
      <div class="mt-6 flex items-center gap-3 w-full">
        <button 
          type="button"
          @click="emit('cancel')"
          class="flex-1 px-4 py-2 text-sm font-semibold text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-xl transition-colors cursor-pointer active:scale-98"
        >
          取消
        </button>
        <button 
          type="button"
          @click="emit('confirm')"
          class="flex-1 px-4 py-2 text-sm font-semibold text-white bg-indigo-600 hover:bg-indigo-700 rounded-xl transition-colors shadow-sm hover:shadow cursor-pointer active:scale-98"
        >
          确认
        </button>
      </div>
    </div>
  </div>
</template>
