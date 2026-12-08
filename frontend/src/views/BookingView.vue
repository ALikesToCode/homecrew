<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import { api, errorMessage, unwrap, type Booking } from '@/api/client'
import BookingActions from '@/components/BookingActions.vue'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StarRating from '@/components/StarRating.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { dateTime, money, timeOnly } from '@/format'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const auth = useAuthStore()
const booking = ref<Booking | null>(null)
const error = ref<string | null>(null)
const notice = ref<string | null>(null)
const rating = ref(5)
const comment = ref('')
const busy = ref(false)

const isCustomer = computed(() => auth.role === 'customer')
const canPay = computed(
  () =>
    isCustomer.value && booking.value?.status === 'completed' && booking.value.payment_status !== 'paid',
)
const canReview = computed(
  () => isCustomer.value && booking.value?.status === 'completed' && booking.value.review_rating == null,
)

async function load(): Promise<void> {
  try {
    booking.value = await unwrap(
      api.GET('/api/v1/bookings/{booking_id}', {
        params: { path: { booking_id: Number(route.params.id) } },
      }),
    )
  } catch (e) {
    error.value = errorMessage(e)
  }
}

async function pay(): Promise<void> {
  if (!booking.value) return
  busy.value = true
  try {
    const checkout = await unwrap(
      api.POST('/api/v1/bookings/{booking_id}/payment', {
        params: { path: { booking_id: booking.value.id } },
      }),
    )
    window.location.assign(checkout.checkout_url)
  } catch (e) {
    error.value = errorMessage(e)
    busy.value = false
  }
}

async function review(): Promise<void> {
  if (!booking.value) return
  busy.value = true
  try {
    await unwrap(
      api.POST('/api/v1/bookings/{booking_id}/review', {
        params: { path: { booking_id: booking.value.id } },
        body: { rating: rating.value, comment: comment.value },
      }),
    )
    notice.value = 'Thanks for the review.'
    await load()
  } catch (e) {
    error.value = errorMessage(e)
  } finally {
    busy.value = false
  }
}

function updated(next: Booking): void {
  booking.value = next
  error.value = null
  notice.value = `Booking is now ${next.status}.`
}

watch(() => route.params.id, load, { immediate: true })
</script>

<template>
  <ErrorAlert :message="error" />
  <p v-if="notice" class="alert" role="status">{{ notice }}</p>
  <div v-if="booking" class="stack" style="max-width: 720px">
    <div class="row spread">
      <h1>Booking #{{ booking.id }}</h1>
      <div class="row">
        <StatusBadge :status="booking.status" data-testid="booking-status" />
        <StatusBadge v-if="booking.payment_status" :status="booking.payment_status" data-testid="payment-status" />
      </div>
    </div>
    <div class="card">
      <h2>{{ booking.service.name }}</h2>
      <p>{{ dateTime(booking.starts_at) }} – {{ timeOnly(booking.ends_at) }}</p>
      <table>
        <tbody>
          <tr>
            <th scope="row">Customer</th>
            <td>
              {{ booking.customer.full_name }}
              <span v-if="booking.customer.phone" class="muted"> · {{ booking.customer.phone }}</span>
            </td>
          </tr>
          <tr>
            <th scope="row">Professional</th>
            <td>
              {{ booking.professional.full_name }}
              <span v-if="booking.professional.phone" class="muted"> · {{ booking.professional.phone }}</span>
            </td>
          </tr>
          <tr>
            <th scope="row">Address</th>
            <td>{{ booking.address }}</td>
          </tr>
          <tr v-if="booking.notes">
            <th scope="row">Notes</th>
            <td>{{ booking.notes }}</td>
          </tr>
          <tr>
            <th scope="row">Price</th>
            <td>{{ money(booking.price_minor, booking.currency) }}</td>
          </tr>
          <tr v-if="booking.status_reason">
            <th scope="row">Reason</th>
            <td>{{ booking.status_reason }}</td>
          </tr>
          <tr v-if="booking.review_rating">
            <th scope="row">Review</th>
            <td><StarRating :value="booking.review_rating" /></td>
          </tr>
        </tbody>
      </table>
      <p v-if="booking.status === 'requested' && isCustomer" class="small muted" style="margin-top: 1rem">
        Waiting for the professional to accept. Contact details are shared once they do.
      </p>
    </div>

    <BookingActions :booking="booking" @updated="updated" @failed="(m) => (error = m)" />

    <div v-if="canPay" class="card">
      <h2>Pay for this job</h2>
      <p>The professional marked the job done. Pay {{ money(booking.price_minor, booking.currency) }} to close it.</p>
      <button class="btn" type="button" :disabled="busy" data-testid="pay" @click="pay">Pay now</button>
    </div>

    <form v-if="canReview" class="card" @submit.prevent="review">
      <h2>How did it go?</h2>
      <div class="field">
        <label for="rating">Rating</label>
        <select id="rating" v-model.number="rating" style="width: auto">
          <option v-for="n in [5, 4, 3, 2, 1]" :key="n" :value="n">{{ n }} star{{ n > 1 ? 's' : '' }}</option>
        </select>
      </div>
      <div class="field">
        <label for="comment">Comment</label>
        <textarea id="comment" v-model="comment" maxlength="2000" />
      </div>
      <button class="btn" type="submit" :disabled="busy">Post review</button>
    </form>
  </div>
</template>
