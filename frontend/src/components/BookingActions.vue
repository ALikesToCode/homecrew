<script setup lang="ts">
import { ref } from 'vue'

import { api, errorMessage, unwrap, type Booking, type BookingAction } from '@/api/client'

const props = defineProps<{ booking: Booking }>()
const emit = defineEmits<{ updated: [booking: Booking]; failed: [message: string] }>()

const LABELS: Record<BookingAction, string> = {
  accept: 'Accept',
  reject: 'Reject',
  cancel: 'Cancel booking',
  complete: 'Mark done',
}
const NEEDS_CONFIRM: BookingAction[] = ['reject', 'cancel']
const busy = ref(false)

async function run(action: BookingAction): Promise<void> {
  let reason: string | null = null
  if (NEEDS_CONFIRM.includes(action)) {
    const answer = window.prompt(`${LABELS[action]}: add a short reason (optional)`)
    if (answer === null) return
    reason = answer.trim() || null
  }
  busy.value = true
  try {
    const updated = await unwrap(
      api.POST('/api/v1/bookings/{booking_id}/transitions', {
        params: { path: { booking_id: props.booking.id } },
        body: { action, reason },
      }),
    )
    emit('updated', updated)
  } catch (e) {
    emit('failed', errorMessage(e))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="row">
    <button
      v-for="action in booking.allowed_actions"
      :key="action"
      type="button"
      class="btn small"
      :class="{ danger: NEEDS_CONFIRM.includes(action) }"
      :disabled="busy"
      :data-testid="`action-${action}`"
      @click="run(action)"
    >
      {{ LABELS[action] }}
    </button>
  </div>
</template>
