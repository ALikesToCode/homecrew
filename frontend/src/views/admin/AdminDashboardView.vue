<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { api, errorMessage, unwrap, type Schemas } from '@/api/client'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { money } from '@/format'

const stats = ref<Schemas['AnalyticsOut'] | null>(null)
const error = ref<string | null>(null)

const count = (rows: Schemas['StatusCount'][] | undefined, key: string) =>
  rows?.find((r) => r.status === key)?.count ?? 0
const peak = computed(() => Math.max(1, ...(stats.value?.bookings_last_30_days.map((d) => d.bookings) ?? [])))
const totalBookings = computed(() =>
  (stats.value?.bookings_by_status ?? []).reduce((sum, r) => sum + r.count, 0),
)

onMounted(async () => {
  try {
    stats.value = await unwrap(api.GET('/api/v1/admin/analytics'))
  } catch (e) {
    error.value = errorMessage(e)
  }
})
</script>

<template>
  <div class="page-head">
    <h1>Dashboard</h1>
  </div>
  <ErrorAlert :message="error" />
  <template v-if="stats">
    <div class="grid" style="margin-bottom: 1rem; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr))">
      <div class="card">
        <p class="muted small">Revenue collected</p>
        <p class="stat" data-testid="revenue">{{ money(stats.revenue_minor, stats.currency) }}</p>
      </div>
      <div class="card">
        <p class="muted small">Bookings</p>
        <p class="stat">{{ totalBookings }}</p>
        <p class="small muted">{{ count(stats.bookings_by_status, 'requested') }} waiting for a professional</p>
      </div>
      <div class="card">
        <p class="muted small">Professionals to verify</p>
        <p class="stat">{{ count(stats.professionals_by_status, 'pending') }}</p>
        <RouterLink to="/admin/professionals" class="small">Review queue</RouterLink>
      </div>
      <div class="card">
        <p class="muted small">Average rating</p>
        <p class="stat">{{ stats.average_rating?.toFixed(2) ?? '–' }}</p>
      </div>
    </div>

    <div class="grid" style="grid-template-columns: repeat(auto-fit, minmax(320px, 1fr))">
      <section class="card">
        <h2>Bookings created, last 30 days</h2>
        <div class="bars" role="img" :aria-label="`Bookings per day, peak ${peak}`">
          <span
            v-for="d in stats.bookings_last_30_days"
            :key="d.day"
            :style="{ height: `${(d.bookings / peak) * 100}%` }"
            :title="`${d.day}: ${d.bookings}`"
          />
        </div>
      </section>
      <section class="card">
        <h2>Top services</h2>
        <table>
          <tbody>
            <tr v-for="s in stats.top_services" :key="s.service_id">
              <td>{{ s.name }}</td>
              <td style="text-align: right">{{ s.bookings }}</td>
            </tr>
          </tbody>
        </table>
      </section>
      <section class="card">
        <h2>Bookings by status</h2>
        <table>
          <tbody>
            <tr v-for="s in stats.bookings_by_status" :key="s.status">
              <td style="text-transform: capitalize">{{ s.status }}</td>
              <td style="text-align: right">{{ s.count }}</td>
            </tr>
          </tbody>
        </table>
      </section>
      <section class="card">
        <h2>Users</h2>
        <table>
          <tbody>
            <tr v-for="s in stats.users_by_role" :key="s.status">
              <td style="text-transform: capitalize">{{ s.status }}</td>
              <td style="text-align: right">{{ s.count }}</td>
            </tr>
          </tbody>
        </table>
      </section>
    </div>
  </template>
</template>
