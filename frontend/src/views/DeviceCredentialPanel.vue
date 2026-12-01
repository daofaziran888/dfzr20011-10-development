<template>
  <section class="cred-panel" data-testid="credential-summary-panel">
    <div class="panel-head">
      <h3>当前生效用机凭据</h3>
      <button class="btn" type="button" @click="load">刷新</button>
    </div>
    <p class="panel-tip muted">
      规则：一台仪器同一时间仅一个班次持生效凭据；交班签收自动作废旧班次凭据；同一签收重传多遍只返回同一份生效凭据，下一班仍可另行交接。
    </p>
    <div class="cred-cards">
      <article v-for="item in permissions" :key="item.device_id" class="cred-card" :data-testid="`cred-card-${item.设备编号}`">
        <h4>{{ item.设备编号 }} <span class="muted">{{ item.设备类型 }}</span></h4>
        <template v-if="item.active">
          <p>持有效限：<strong>{{ item.active.所属班次 }}</strong> / {{ item.active.借用人 }}</p>
          <p class="muted">凭据编号：{{ item.active.凭据编号 }}｜确认时间：{{ item.active.确认时间 }}</p>
        </template>
        <p v-else class="muted">当前无生效凭据</p>
        <p v-if="item.pending_requests.length" class="warn-text">
          待确认申请：{{ item.pending_requests.length }} 条
        </p>
      </article>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { listDevicePermissions, type DevicePermission } from '@/api/backend-service'

const permissions = ref<DevicePermission[]>([])

async function load() {
  const payload = await listDevicePermissions()
  permissions.value = payload.items
}

onMounted(load)
</script>
