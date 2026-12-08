<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ page: number; pageSize: number; total: number }>()
const emit = defineEmits<{ change: [page: number] }>()
const pages = computed(() => Math.max(1, Math.ceil(props.total / props.pageSize)))
</script>

<template>
  <nav v-if="pages > 1" class="pager" aria-label="Pages">
    <button type="button" class="btn chip small" :disabled="page <= 1" @click="emit('change', page - 1)">
      Previous
    </button>
    <span class="small muted">Page {{ page }} of {{ pages }}</span>
    <button
      type="button"
      class="btn chip small"
      :disabled="page >= pages"
      @click="emit('change', page + 1)"
    >
      Next
    </button>
  </nav>
</template>
