<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { api, errorMessage, unwrap, type Schemas } from '@/api/client'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PagerNav from '@/components/PagerNav.vue'
import { dateTime } from '@/format'

const notes = ref<Schemas['Page_NotificationOut_'] | null>(null)
const page = ref(1)
const error = ref<string | null>(null)

async function load(): Promise<void> {
  try {
    notes.value = await unwrap(
      api.GET('/api/v1/notifications', { params: { query: { page: page.value } } }),
    )
  } catch (e) {
    error.value = errorMessage(e)
  }
}

async function readAll(): Promise<void> {
  await unwrap(api.POST('/api/v1/notifications/read-all'))
  await load()
}

onMounted(load)
</script>

<template>
  <div class="page-head row spread">
    <h1>Notifications</h1>
    <button type="button" class="btn secondary small" @click="readAll">Mark all read</button>
  </div>
  <ErrorAlert :message="error" />
  <p v-if="notes && notes.total === 0" class="muted">No notifications.</p>
  <div v-if="notes" class="card">
    <table>
      <tbody>
        <tr v-for="n in notes.items" :key="n.id" :style="{ fontWeight: n.read_at ? 400 : 600 }">
          <td>{{ n.message }}</td>
          <td class="small muted">{{ dateTime(n.created_at) }}</td>
          <td>
            <RouterLink v-if="n.booking_id" :to="`/bookings/${n.booking_id}`" class="small">Open</RouterLink>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
  <PagerNav
    v-if="notes"
    :page="notes.page"
    :page-size="notes.page_size"
    :total="notes.total"
    @change="(p) => { page = p; load() }"
  />
</template>
