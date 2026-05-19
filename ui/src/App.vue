<script setup lang="ts">
import NavSidebar from './components/NavSidebar.vue'
import TopHeader from './components/TopHeader.vue'
</script>

<template>
  <div id="app" class="min-h-screen bg-slate-50">
    <NavSidebar />
    <TopHeader />

    <!-- Main content area -->
    <main class="ml-16 lg:ml-56 pt-14 min-h-screen transition-all duration-200">
      <div class="p-6">
        <router-view />
      </div>
    </main>
  </div>
</template>
