<script setup lang="ts">
import { ref, watch } from 'vue'
import { RouterLink } from 'vue-router'

import { api, errorMessage, unwrap, type BookingStatus, type Schemas } from '@/api/client'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PagerNav from '@/components/PagerNav.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { dateTime, money } from '@/format'

const FILTERS: { label: string; statuses: BookingStatus[] }[] = [
  { label: 'Upcoming', statuses: ['requested', 'accepted'] },
  { label: 'Done', statuses: ['completed'] },
  { label: 'Closed', statuses: ['rejected', 'cancelled'] },
  { label: 'All', statuses: [] },
]
const filter = ref(0)
const page = ref(1)
const bookings = ref<Schemas['Page_BookingOut_'] | null>(null)
const error = ref<string | null>(null)

async function load(): Promise<void> {
  try {
    const statuses = FILTERS[filter.value]?.statuses ?? []
    bookings.value = await unwrap(
      api.GET('/api/v1/bookings', {
        params: { query: { status: statuses.length ? statuses : undefined, page: page.value } },
      }),
    )
  } catch (e) {
    error.value = errorMessage(e)
  }
}

watch([filter, page], load, { immediate: true })
</script>

<template>
  <div class="page-head row spread">
    <h1>My bookings</h1>
    <RouterLink to="/" class="btn secondary small">Book something</RouterLink>
  </div>
  <div class="row" style="margin-bottom: 1rem">
    <button
      v-for="(f, i) in FILTERS"
      :key="f.label"
      type="button"
      class="btn chip small"
      :aria-pressed="filter === i"
      @click="filter = i; page = 1"
    >
      {{ f.label }}
    </button>
  </div>
  <ErrorAlert :message="error" />
  <p v-if="bookings && bookings.total === 0" class="muted">Nothing here yet.</p>
  <div v-if="bookings" class="stack">
    <RouterLink
      v-for="b in bookings.items"
      :key="b.id"
      :to="`/bookings/${b.id}`"
      class="card"
      data-testid="booking-card"
    >
      <div class="row spread">
        <div>
          <h3>{{ b.service.name }}</h3>
          <p class="small muted">{{ dateTime(b.starts_at) }} · {{ b.professional.full_name }}</p>
        </div>
        <div class="row">
          <StatusBadge :status="b.status" />
          <StatusBadge v-if="b.payment_status" :status="b.payment_status" />
          <strong>{{ money(b.price_minor, b.currency) }}</strong>
        </div>
      </div>
    </RouterLink>
  </div>
  <PagerNav
    v-if="bookings"
    :page="bookings.page"
    :page-size="bookings.page_size"
    :total="bookings.total"
    @change="(p) => (page = p)"
  />
</template>
