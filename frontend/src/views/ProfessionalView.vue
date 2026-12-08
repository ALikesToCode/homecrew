<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { api, errorMessage, unwrap, type Schemas } from '@/api/client'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StarRating from '@/components/StarRating.vue'
import { addDays, dateTime, duration, isoDay, money, timeOnly } from '@/format'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const pro = ref<Schemas['ProfessionalCard'] | null>(null)
const reviews = ref<Schemas['ReviewOut'][]>([])
const serviceId = ref<number | null>(null)
const day = ref(isoDay(addDays(new Date(), 1)))
const slots = ref<Schemas['SlotOut'][]>([])
const chosen = ref<string | null>(null)
const address = ref('')
const notes = ref('')
const error = ref<string | null>(null)
const busy = ref(false)

const today = isoDay(new Date())
const lastDay = isoDay(addDays(new Date(), 30))
const offer = computed(() => pro.value?.services.find((s) => s.service_id === serviceId.value))

async function loadPro(): Promise<void> {
  const id = Number(route.params.id)
  try {
    pro.value = await unwrap(
      api.GET('/api/v1/professionals/{professional_id}', {
        params: { path: { professional_id: id } },
      }),
    )
    const wanted = Number(route.query.service)
    serviceId.value =
      pro.value.services.find((s) => s.service_id === wanted)?.service_id ??
      pro.value.services[0]?.service_id ??
      null
    const page = await unwrap(
      api.GET('/api/v1/professionals/{professional_id}/reviews', {
        params: { path: { professional_id: id }, query: { page_size: 5 } },
      }),
    )
    reviews.value = page.items
  } catch (e) {
    error.value = errorMessage(e)
  }
}

async function loadSlots(): Promise<void> {
  chosen.value = null
  slots.value = []
  if (!pro.value || serviceId.value === null || !day.value) return
  try {
    slots.value = await unwrap(
      api.GET('/api/v1/professionals/{professional_id}/slots', {
        params: {
          path: { professional_id: pro.value.id },
          query: { service_id: serviceId.value, day: day.value },
        },
      }),
    )
  } catch (e) {
    error.value = errorMessage(e)
  }
}

async function book(): Promise<void> {
  if (!pro.value || serviceId.value === null || !chosen.value) return
  busy.value = true
  error.value = null
  try {
    const booking = await unwrap(
      api.POST('/api/v1/bookings', {
        body: {
          professional_id: pro.value.id,
          service_id: serviceId.value,
          starts_at: chosen.value,
          address: address.value,
          notes: notes.value,
        },
      }),
    )
    await router.push(`/bookings/${booking.id}`)
  } catch (e) {
    error.value = errorMessage(e)
    await loadSlots()
  } finally {
    busy.value = false
  }
}

watch(() => route.params.id, loadPro, { immediate: true })
watch([serviceId, day], loadSlots)
</script>

<template>
  <ErrorAlert :message="error" />
  <div v-if="pro" class="grid" style="grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr); align-items: start">
    <section class="stack">
      <div>
        <h1>{{ pro.full_name }}</h1>
        <p class="muted">{{ pro.city }} · {{ pro.experience_years }} years in the trade</p>
        <StarRating :value="pro.rating_average" :count="pro.rating_count" />
      </div>
      <p>{{ pro.bio }}</p>
      <div class="card">
        <h2>Services</h2>
        <table>
          <tbody>
            <tr v-for="s in pro.services" :key="s.service_id">
              <td>{{ s.name }}</td>
              <td class="muted">{{ duration(s.duration_minutes) }}</td>
              <td style="text-align: right">{{ money(s.price_minor) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="card">
        <h2>Recent reviews</h2>
        <p v-if="reviews.length === 0" class="muted">No reviews yet.</p>
        <div v-for="r in reviews" :key="r.id" class="stack" style="margin-bottom: 1rem">
          <div class="row">
            <StarRating :value="r.rating" />
            <span class="small muted">{{ r.customer_name }} · {{ r.service_name }}</span>
          </div>
          <p v-if="r.comment" class="small">{{ r.comment }}</p>
        </div>
      </div>
    </section>

    <section class="card" aria-labelledby="book-heading">
      <h2 id="book-heading">Book a visit</h2>
      <template v-if="auth.role === 'customer'">
        <div class="field">
          <label for="service">Service</label>
          <select id="service" v-model.number="serviceId">
            <option v-for="s in pro.services" :key="s.service_id" :value="s.service_id">
              {{ s.name }} · {{ money(s.price_minor) }}
            </option>
          </select>
        </div>
        <div class="field">
          <label for="day">Day</label>
          <input id="day" v-model="day" type="date" :min="today" :max="lastDay" />
        </div>
        <fieldset class="field" style="border: 0; padding: 0; margin: 0 0 1rem">
          <legend class="small" style="font-weight: 500; margin-bottom: 0.25rem">Start time</legend>
          <p v-if="slots.length === 0" class="muted small">No free times that day.</p>
          <div class="slots">
            <button
              v-for="slot in slots"
              :key="slot.starts_at"
              type="button"
              class="btn chip small"
              :aria-pressed="chosen === slot.starts_at"
              data-testid="slot"
              @click="chosen = slot.starts_at"
            >
              {{ timeOnly(slot.starts_at) }}
            </button>
          </div>
        </fieldset>
        <form @submit.prevent="book">
          <div class="field">
            <label for="address">Address</label>
            <input id="address" v-model="address" required minlength="5" maxlength="300" />
          </div>
          <div class="field">
            <label for="notes">Notes for the professional</label>
            <textarea id="notes" v-model="notes" maxlength="1000" />
          </div>
          <p v-if="chosen && offer" class="small">
            {{ offer.name }} on {{ dateTime(chosen) }} for <strong>{{ money(offer.price_minor) }}</strong>,
            paid after the job is done.
          </p>
          <button class="btn" type="submit" :disabled="!chosen || busy">Request booking</button>
        </form>
      </template>
      <p v-else-if="!auth.isAuthenticated">
        <RouterLink :to="{ path: '/login', query: { redirect: route.fullPath } }">Sign in</RouterLink>
        as a customer to book.
      </p>
      <p v-else class="muted">Only customer accounts can make bookings.</p>
    </section>
  </div>
</template>
