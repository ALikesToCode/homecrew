<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { api, errorMessage, unwrap, type Schemas } from '@/api/client'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { money } from '@/format'

// Stands in for a payment gateway's hosted page when PAYMENT_PROVIDER=fake. No money moves.
const route = useRoute()
const router = useRouter()
const payment = ref<Schemas['PaymentOut'] | null>(null)
const error = ref<string | null>(null)

onMounted(async () => {
  try {
    payment.value = await unwrap(
      api.GET('/api/v1/payments/{payment_id}', {
        params: { path: { payment_id: Number(route.params.paymentId) } },
      }),
    )
  } catch (e) {
    error.value = errorMessage(e)
  }
})
</script>

<template>
  <div class="card form" style="margin: 0 auto">
    <p class="badge pending">Test mode</p>
    <h1>Checkout</h1>
    <ErrorAlert :message="error" />
    <template v-if="payment">
      <p>
        Booking #{{ payment.booking_id }}:
        <strong>{{ money(payment.amount_minor, payment.currency) }}</strong>
      </p>
      <p class="small muted">This is the built-in fake payment provider. Nothing is charged.</p>
      <div class="row">
        <button
          class="btn"
          type="button"
          data-testid="fake-pay"
          @click="router.push(`/payments/${payment.id}/return`)"
        >
          Pay {{ money(payment.amount_minor, payment.currency) }}
        </button>
        <button
          class="btn secondary"
          type="button"
          @click="router.push(`/bookings/${payment.booking_id}`)"
        >
          Cancel
        </button>
      </div>
    </template>
  </div>
</template>
