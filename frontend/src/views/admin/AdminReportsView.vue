<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'

import { api, downloadFile, errorMessage, unwrap, type Schemas } from '@/api/client'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { dateTime } from '@/format'

const exports = ref<Schemas['ExportOut'][]>([])
const error = ref<string | null>(null)
let timer: ReturnType<typeof setTimeout> | undefined

async function load(): Promise<void> {
  try {
    const page = await unwrap(api.GET('/api/v1/admin/reports', { params: { query: { page_size: 10 } } }))
    exports.value = page.items
    // The worker builds the file in the background; poll until nothing is pending.
    clearTimeout(timer)
    if (exports.value.some((e) => e.status === 'pending')) timer = setTimeout(load, 2000)
  } catch (e) {
    error.value = errorMessage(e)
  }
}

async function start(): Promise<void> {
  error.value = null
  try {
    await unwrap(api.POST('/api/v1/admin/reports/bookings'))
    await load()
  } catch (e) {
    error.value = errorMessage(e)
  }
}

onMounted(load)
onBeforeUnmount(() => clearTimeout(timer))
</script>

<template>
  <div class="page-head row spread">
    <div>
      <h1>Reports</h1>
      <p class="muted">A CSV of every booking with its payment and rating, built by the background worker.</p>
    </div>
    <button type="button" class="btn" @click="start">Export bookings</button>
  </div>
  <ErrorAlert :message="error" />
  <div class="card table-wrap">
    <p v-if="exports.length === 0" class="muted">No exports yet.</p>
    <table v-else>
      <thead>
        <tr>
          <th>Requested</th>
          <th>Status</th>
          <th>Rows</th>
          <th />
        </tr>
      </thead>
      <tbody>
        <tr v-for="e in exports" :key="e.id">
          <td>{{ dateTime(e.created_at) }}</td>
          <td><StatusBadge :status="e.status" /> <span v-if="e.error" class="small">{{ e.error }}</span></td>
          <td>{{ e.row_count ?? '' }}</td>
          <td>
            <button
              v-if="e.status === 'ready'"
              type="button"
              class="btn secondary small"
              @click="downloadFile(`/api/v1/admin/reports/${e.id}/download`, `bookings-${e.id}.csv`)"
            >
              Download
            </button>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
