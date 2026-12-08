<script setup lang="ts">
defineProps<{ message: string | null }>()
</script>

<template>
  <p v-if="message" class="alert error" role="alert">{{ message }}</p>
</template>
