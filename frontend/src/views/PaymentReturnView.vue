<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import { api, errorMessage, unwrap, type Schemas } from '@/api/client'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { money } from '@/format'

const route = useRoute()
const payment = ref<Schemas['PaymentOut'] | null>(null)
const error = ref<string | null>(null)

onMounted(async () => {
  try {
    payment.value = await unwrap(
      api.POST('/api/v1/payments/{payment_id}/confirm', {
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
    <h1>Payment</h1>
    <ErrorAlert :message="error" />
    <p v-if="!payment && !error" class="muted">Checking with the payment provider…</p>
    <template v-if="payment">
      <p v-if="payment.status === 'paid'" class="alert" role="status" data-testid="payment-result">
        Paid {{ money(payment.amount_minor, payment.currency) }}. Thank you.
      </p>
      <p v-else-if="payment.status === 'failed'" class="alert error" role="status">
        The payment did not go through.
      </p>
      <p v-else class="alert warn" role="status">
        The provider has not confirmed the payment yet. Refresh in a moment.
      </p>
      <RouterLink :to="`/bookings/${payment.booking_id}`" class="btn secondary">Back to the booking</RouterLink>
    </template>
  </div>
</template>
