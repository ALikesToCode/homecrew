<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'

import { api, errorMessage, unwrap, type Booking, type BookingStatus, type Schemas } from '@/api/client'
import BookingActions from '@/components/BookingActions.vue'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PagerNav from '@/components/PagerNav.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { dateTime, money } from '@/format'

const FILTERS: { label: string; statuses: BookingStatus[] }[] = [
  { label: 'New requests', statuses: ['requested'] },
  { label: 'Upcoming', statuses: ['accepted'] },
  { label: 'Done', statuses: ['completed'] },
  { label: 'All', statuses: [] },
]
const filter = ref(0)
const page = ref(1)
const jobs = ref<Schemas['Page_BookingOut_'] | null>(null)
const profile = ref<Schemas['ProfileOut'] | null>(null)
const error = ref<string | null>(null)

async function load(): Promise<void> {
  try {
    const statuses = FILTERS[filter.value]?.statuses ?? []
    jobs.value = await unwrap(
      api.GET('/api/v1/bookings', {
        params: { query: { status: statuses.length ? statuses : undefined, page: page.value } },
      }),
    )
  } catch (e) {
    error.value = errorMessage(e)
  }
}

function replace(updated: Booking): void {
  if (!jobs.value) return
  jobs.value.items = jobs.value.items.map((b) => (b.id === updated.id ? updated : b))
}

watch([filter, page], load, { immediate: true })
onMounted(async () => {
  profile.value = await unwrap(api.GET('/api/v1/me/profile')).catch(() => null)
})
</script>

<template>
  <div class="page-head">
    <h1>Jobs</h1>
  </div>
  <p v-if="profile && profile.verification_status !== 'verified'" class="alert warn">
    <template v-if="profile.verification_status === 'pending'">
      Your profile is waiting for verification. Customers cannot find you until an admin approves it.
    </template>
    <template v-else>Verification was not approved: {{ profile.rejection_reason }}</template>
    <RouterLink to="/pro/profile"> Update your profile and documents.</RouterLink>
  </p>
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
  <p v-if="jobs && jobs.total === 0" class="muted">No jobs here.</p>
  <div v-if="jobs" class="stack">
    <article v-for="job in jobs.items" :key="job.id" class="card" data-testid="job-card">
      <div class="row spread">
        <div>
          <h3>
            <RouterLink :to="`/bookings/${job.id}`">{{ job.service.name }}</RouterLink>
          </h3>
          <p class="small muted">
            {{ dateTime(job.starts_at) }} · {{ job.customer.full_name }} · {{ job.address }}
          </p>
          <p v-if="job.notes" class="small">“{{ job.notes }}”</p>
        </div>
        <div class="row">
          <StatusBadge :status="job.status" />
          <StatusBadge v-if="job.payment_status" :status="job.payment_status" />
          <strong>{{ money(job.price_minor, job.currency) }}</strong>
        </div>
      </div>
      <BookingActions :booking="job" @updated="replace" @failed="(m) => (error = m)" />
    </article>
  </div>
  <PagerNav
    v-if="jobs"
    :page="jobs.page"
    :page-size="jobs.page_size"
    :total="jobs.total"
    @change="(p) => (page = p)"
  />
</template>
