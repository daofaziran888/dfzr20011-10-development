<template>
  <section class="cred-panel" data-testid="device-permission-panel">
    <div class="panel-head">
      <h3>设备借用与有效权限</h3>
      <button class="btn" type="button" data-testid="refresh-permissions" @click="loadPermissions">刷新权限</button>
    </div>
    <p v-if="message" :class="['panel-message', messageOk ? 'ok-text' : 'error-text']">{{ message }}</p>
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr><th>设备编号</th><th>设备类型</th><th>当前持有效限</th><th>待确认借用申请</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="item in permissions" :key="item.device_id" :data-testid="`perm-row-${item.设备编号}`">
            <td>{{ item.设备编号 }}</td>
            <td>{{ item.设备类型 }}</td>
            <td>
              <template v-if="item.active">
                <strong>{{ item.active.所属班次 }}</strong> / {{ item.active.借用人 }}
                <span class="muted">（{{ item.active.凭据编号 }}）</span>
              </template>
              <span v-else class="muted">无生效凭据</span>
            </td>
            <td>
              <span v-if="!item.pending_requests.length" class="muted">—</span>
              <ul v-else class="pending-list">
                <li v-for="req in item.pending_requests" :key="req.id">
                  {{ req.所属班次 }} · {{ req.借用人 }}
                  <button
                    class="link"
                    type="button"
                    :data-testid="`confirm-borrow-${req.id}`"
                    @click="confirmRequest(Number(req.id))"
                  >确认借用</button>
                  <button
                    class="link"
                    type="button"
                    :data-testid="`handover-${req.id}`"
                    @click="handover(Number(req.id))"
                  >交班签收</button>
                </li>
              </ul>
            </td>
            <td>
              <button class="link" type="button" @click="openBorrow(item.设备编号)">提交借用申请</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="showBorrow" class="modal-backdrop" data-testid="borrow-modal">
      <form class="modal" @submit.prevent="submitBorrow">
        <h3>监测仪借用申请（{{ form.设备编号 }}）</h3>
        <label class="create-field"><span>借用人 *</span>
          <input v-model="form.借用人" data-testid="borrow-borrower" required />
        </label>
        <label class="create-field"><span>所属班次 *</span>
          <input v-model="form.所属班次" data-testid="borrow-shift" placeholder="如：白班 / 晚班" required />
        </label>
        <label class="create-field"><span>交接班次（交班签收时填写）</span>
          <input v-model="form.交接班次" data-testid="borrow-handover-shift" placeholder="普通借用可留空" />
        </label>
        <label class="create-field"><span>幂等键（回执重传去重用，留空自动生成）</span>
          <input v-model="form.幂等键" data-testid="borrow-idem" placeholder="同一申请重传请保持一致" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showBorrow = false">取消</button>
          <button class="btn primary" data-testid="submit-borrow" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '送出借用确认' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  listDevicePermissions,
  runAction,
  submitBorrowRequest,
  type DevicePermission,
} from '@/api/backend-service'

const emit = defineEmits<{ (event: 'changed'): void }>()

const permissions = ref<DevicePermission[]>([])
const message = ref('')
const messageOk = ref(true)
const showBorrow = ref(false)
const submitting = ref(false)
const form = ref<Record<string, string>>({
  设备编号: '', 借用人: '', 所属班次: '', 交接班次: '', 幂等键: '',
})

function notify(text: string, ok = true) {
  message.value = text
  messageOk.value = ok
}

async function loadPermissions() {
  try {
    const payload = await listDevicePermissions()
    permissions.value = payload.items
  } catch (error) {
    notify(error instanceof Error ? error.message : '设备权限读取失败', false)
  }
}

function openBorrow(deviceNo: string) {
  form.value = { 设备编号: deviceNo, 借用人: '', 所属班次: '', 交接班次: '', 幂等键: '' }
  message.value = ''
  showBorrow.value = true
}

async function submitBorrow() {
  submitting.value = true
  try {
    const values: Record<string, string> = { 设备编号: form.value.设备编号 }
    for (const key of ['借用人', '所属班次', '交接班次', '幂等键']) {
      if (form.value[key]) values[key] = form.value[key]
    }
    const result = await submitBorrowRequest(values)
    if (!result.ok) throw new Error(result.message)
    showBorrow.value = false
    notify(`借用申请已登记（凭据 ${result.entry?.凭据编号 ?? ''}），可在下方待确认列表执行确认`)
    emit('changed')
    await loadPermissions()
  } catch (error) {
    notify(error instanceof Error ? error.message : '借用申请失败', false)
  } finally {
    submitting.value = false
  }
}

async function confirmRequest(id: number) {
  try {
    const result = await runAction('device_credential', id, '确认借用')
    if (!result.ok) throw new Error(result.message)
    notify(result.message)
    emit('changed')
    await loadPermissions()
  } catch (error) {
    notify(error instanceof Error ? error.message : '确认借用失败', false)
  }
}

async function handover(id: number) {
  try {
    const result = await runAction('device_credential', id, '交班签收')
    if (!result.ok) throw new Error(result.message)
    notify(result.message)
    emit('changed')
    await loadPermissions()
  } catch (error) {
    notify(error instanceof Error ? error.message : '交班签收失败', false)
  }
}

onMounted(loadPermissions)
</script>
