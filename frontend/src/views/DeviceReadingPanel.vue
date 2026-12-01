<template>
  <section class="cred-panel" data-testid="device-reading-panel">
    <div class="panel-head">
      <h3>设备读数登记（凭采样用机凭据）</h3>
    </div>
    <p class="panel-tip muted">
      水质采样根据采样用机凭据接收手机送来的设备读数：持生效凭据的班次提交正式样本，其他班次的样本保留为待核，确认归属后方可正式记录。
    </p>
    <p v-if="message" :class="['panel-message', messageOk ? 'ok-text' : 'warn-text']" data-testid="reading-message">
      {{ message }}
    </p>
    <form class="reading-form" @submit.prevent="submit">
      <label class="create-field">
        <span>用机凭据 *</span>
        <select v-model="credentialId" data-testid="reading-credential" required>
          <option value="" disabled>请选择本机持有的用机凭据</option>
          <option v-for="cred in credentials" :key="cred.id" :value="cred.id">
            {{ cred.凭据编号 }}｜{{ cred.设备编号 }}｜{{ cred.所属班次 }}·{{ cred.借用人 }}（{{ cred.status }}）
          </option>
        </select>
      </label>
      <label class="create-field"><span>采样点 *</span>
        <input v-model="form.采样点" data-testid="reading-point" required />
      </label>
      <div class="reading-grid">
        <label class="create-field"><span>pH值 *</span>
          <input v-model="form.pH值" data-testid="reading-ph" required />
        </label>
        <label class="create-field"><span>溶解氧 *</span>
          <input v-model="form.溶解氧" data-testid="reading-do" placeholder="如 6.2mg/L" required />
        </label>
        <label class="create-field"><span>浊度值</span>
          <input v-model="form.浊度值" data-testid="reading-turbidity" placeholder="如 9.8NTU" />
        </label>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="submit-reading" type="submit" :disabled="submitting">
          {{ submitting ? '提交中…' : '提交设备读数' }}
        </button>
      </div>
    </form>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { listEntries, registerDeviceReading } from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const emit = defineEmits<{ (event: 'changed'): void }>()

const credentials = ref<EntryRow[]>([])
const credentialId = ref('')
const submitting = ref(false)
const message = ref('')
const messageOk = ref(true)
const form = ref<Record<string, string>>({ 采样点: '', pH值: '', 溶解氧: '', 浊度值: '' })

async function loadCredentials() {
  const payload = await listEntries('device_credential', {})
  // 现场只展示仍可使用的凭据（待确认/生效中），已失效凭据仅供历史回查。
  credentials.value = payload.items.filter((row) => row.status !== '已失效')
}

async function submit() {
  if (!credentialId.value) {
    message.value = '请先选择采样用机凭据'
    messageOk.value = false
    return
  }
  submitting.value = true
  try {
    const result = await registerDeviceReading(Number(credentialId.value), { ...form.value })
    message.value = result.message
    messageOk.value = result.ok && result.entry?.status === '已确认'
    if (result.ok) {
      form.value = { 采样点: '', pH值: '', 溶解氧: '', 浊度值: '' }
      emit('changed')
    }
  } catch (error) {
    message.value = error instanceof Error ? error.message : '设备读数登记失败'
    messageOk.value = false
  } finally {
    submitting.value = false
  }
}

onMounted(loadCredentials)
</script>
