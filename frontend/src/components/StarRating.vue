<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ value: number | null | undefined; count?: number }>()
const filled = computed(() => Math.round(props.value ?? 0))
</script>

<template>
  <span v-if="value != null" class="small">
    <span class="stars" aria-hidden="true">{{ '★'.repeat(filled) }}{{ '☆'.repeat(5 - filled) }}</span>
    <span class="sr-only">Rated</span>
    {{ value.toFixed(1) }}<span v-if="count !== undefined" class="muted"> ({{ count }})</span>
  </span>
  <span v-else class="muted small">No reviews yet</span>
</template>
