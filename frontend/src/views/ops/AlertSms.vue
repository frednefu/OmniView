<template>
  <div class="alert-sms-page">
    <div class="page-header">
      <div>
        <h2>告警短信</h2>
        <p class="page-desc">服务器安全告警汇总短信 · 发送规则 · 事件与发送记录 · 支持手动发送</p>
      </div>
      <div class="header-actions">
        <el-button v-if="authStore.can('system_settings', 'view')" :icon="Setting" @click="$router.push('/sys/settings')">短信配置</el-button>
        <el-button :icon="Refresh" :loading="loadingOverview" @click="refreshAll">刷新</el-button>
      </div>
    </div>

    <!-- 概览卡片 -->
    <div class="summary-row">
      <div class="summary-card" @click="switchRecords('')">
        <div class="summary-icon primary"><el-icon :size="18"><Bell /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.events_total || 0 }}</div>
          <div class="summary-label">发送事件 · 今日 {{ summary.events_today || 0 }}</div>
        </div>
      </div>
      <div class="summary-card" @click="activeTab = 'events'">
        <div class="summary-icon all"><el-icon :size="18"><Warning /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.alerts_total || 0 }}</div>
          <div class="summary-label">已汇总告警 · 今日 {{ summary.alerts_today || 0 }}</div>
        </div>
      </div>
      <div class="summary-card warning" @click="switchRecords('pending')">
        <div class="summary-icon warning"><el-icon :size="18"><Clock /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.records_pending || 0 }}</div>
          <div class="summary-label">待发送记录（可手动发送）</div>
        </div>
      </div>
      <div class="summary-card success" @click="switchRecords('sent')">
        <div class="summary-icon success"><el-icon :size="18"><CircleCheck /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.records_sent || 0 }}</div>
          <div class="summary-label">已发送 · 手动 {{ summary.manual_sent_total || 0 }}</div>
        </div>
      </div>
      <div class="summary-card danger" @click="switchRecords('failed')">
        <div class="summary-icon danger"><el-icon :size="18"><Warning /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.records_failed || 0 }}</div>
          <div class="summary-label">发送失败 · 跳过 {{ summary.records_skipped || 0 }}</div>
        </div>
      </div>
      <div class="summary-card">
        <div class="summary-icon all"><el-icon :size="18"><Timer /></el-icon></div>
        <div class="summary-info">
          <div class="summary-value">{{ summary.unprocessed_alerts || 0 }}</div>
          <div class="summary-label">待生成新告警 · 下次 {{ (rules.next_send_at || '-').slice(11) }}</div>
        </div>
      </div>
    </div>

    <div class="table-card">
      <el-tabs v-model="activeTab" class="ops-tabs">
        <!-- ═══════════ 发送记录 ═══════════ -->
        <el-tab-pane label="发送记录" name="records">
          <div class="filter-bar">
            <el-input v-model="recordFilters.search" placeholder="搜索接收人 / 工号 / 手机号 / 服务器 / 部门 / 内容" clearable style="width: 340px" @keyup.enter="searchRecords" @clear="searchRecords">
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <el-select v-model="recordFilters.status" placeholder="发送状态" clearable style="width: 130px" @change="searchRecords">
              <el-option label="待发送" value="pending" />
              <el-option label="已发送" value="sent" />
              <el-option label="发送失败" value="failed" />
              <el-option label="已跳过" value="skipped" />
            </el-select>
            <el-tag v-if="recordFilters.event_id" closable type="primary" effect="plain" @close="clearRecordEvent">事件 #{{ recordFilters.event_id }}</el-tag>
            <el-button type="primary" @click="searchRecords">查询</el-button>
            <el-button @click="resetRecordFilters">重置</el-button>
            <span class="total-hint">共 {{ recordPage.total }} 条</span>
          </div>
          <el-table :data="recordPage.items" stripe v-loading="loadingRecords" style="width: 100%" row-key="id">
            <template #empty><el-empty description="暂无告警短信发送记录" :image-size="70" /></template>
            <el-table-column label="生成时间 / 时段" width="155">
              <template #default="{ row }">
                <div>{{ formatTs(row.created_at) }}</div>
                <div class="sub-line">{{ row.period_key || ('事件 #' + row.event_id) }}</div>
              </template>
            </el-table-column>
            <el-table-column label="接收人" min-width="150" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="strong-name">{{ row.user_name || '-' }}<span v-if="row.user_gh" class="sub-inline">({{ row.user_gh }})</span></div>
                <div class="sub-line">{{ row.department_name || '-' }}</div>
              </template>
            </el-table-column>
            <el-table-column label="角色" width="96" align="center">
              <template #default="{ row }"><el-tag size="small" effect="plain" :type="row.role_type === '管理员' ? 'primary' : 'success'">{{ row.role_type || '-' }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="mobile" label="手机号" width="122" show-overflow-tooltip />
            <el-table-column label="服务器 / 告警" min-width="210" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="strong-name ellipsis">{{ row.server_names || '-' }}</div>
                <div class="severity-line">
                  <span class="sub-line">新增 {{ row.alert_count }} 条</span>
                  <el-tag v-if="row.critical_count" size="small" type="danger" effect="dark">严重 {{ row.critical_count }}</el-tag>
                  <el-tag v-if="row.high_count" size="small" type="danger">高危 {{ row.high_count }}</el-tag>
                  <el-tag v-if="row.middle_count" size="small" type="warning">中危 {{ row.middle_count }}</el-tag>
                  <el-tag v-if="row.low_count" size="small" type="info">低危 {{ row.low_count }}</el-tag>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="短信内容摘要" min-width="250" show-overflow-tooltip>
              <template #default="{ row }">{{ row.content_preview || '-' }}</template>
            </el-table-column>
            <el-table-column label="状态" width="122">
              <template #default="{ row }">
                <el-tag :type="recordStatusTag(row.status)" size="small" :effect="row.status === 'sent' ? 'dark' : 'plain'">{{ row.status_label || row.status }}</el-tag>
                <div v-if="row.status_reason" class="sub-line" :class="{ 'error-text': row.status === 'failed' }">{{ row.status_reason }}</div>
                <div v-if="row.error_message" class="sub-line error-text ellipsis" :title="row.error_message">{{ row.error_message }}</div>
              </template>
            </el-table-column>
            <el-table-column label="触发 / 发送时间" width="145">
              <template #default="{ row }">
                <div>{{ row.trigger_label || '-' }}</div>
                <div class="sub-line">{{ row.sent_at ? formatTs(row.sent_at) : '-' }}</div>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="108" fixed="right" align="center">
              <template #default="{ row }">
                <div class="action-icons">
                  <el-tooltip content="查看记录详情" placement="top">
                    <el-button link type="primary" :icon="View" size="small" @click="openRecordDetail(row)" />
                  </el-tooltip>
                  <el-tooltip v-if="row.status === 'pending' || row.status === 'failed'" :content="canEdit ? '手动发送短信' : '当前角色无编辑/发送权限'" placement="top">
                    <span>
                      <el-button
                        link
                        type="success"
                        :icon="Promotion"
                        size="small"
                        :loading="sendingId === row.id"
                        :disabled="!canEdit || !row.mobile"
                        @click="doManualSend(row, false)"
                      />
                    </span>
                  </el-tooltip>
                </div>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-wrap" v-if="recordPage.total > 0">
            <el-pagination v-model:current-page="recordPage.page" v-model:page-size="recordPage.size" :total="recordPage.total"
              :page-sizes="[10, 20, 50, 100]" layout="total, sizes, prev, pager, next" background
              @size-change="searchRecords" @current-change="fetchRecords" />
          </div>
        </el-tab-pane>

        <!-- ═══════════ 发送事件 ═══════════ -->
        <el-tab-pane label="发送事件" name="events">
          <div class="filter-bar">
            <el-select v-model="eventFilters.status" placeholder="事件状态" clearable style="width: 140px" @change="searchEvents">
              <el-option label="待发送" value="pending" />
              <el-option label="已发送" value="sent" />
              <el-option label="部分发送" value="partial" />
              <el-option label="发送失败" value="failed" />
              <el-option label="已跳过" value="skipped" />
              <el-option label="暂无接收人" value="no_recipient" />
            </el-select>
            <el-button type="primary" @click="searchEvents">查询</el-button>
            <el-button @click="resetEventFilters">重置</el-button>
            <span class="total-hint">共 {{ eventPage.total }} 个事件</span>
          </div>
          <el-table :data="eventPage.items" stripe v-loading="loadingEvents" style="width: 100%" row-key="id">
            <template #empty><el-empty description="暂无告警短信发送事件" :image-size="70" /></template>
            <el-table-column label="事件 / 时段" width="175">
              <template #default="{ row }">
                <div class="strong-name">事件 #{{ row.id }}</div>
                <div class="sub-line">{{ row.period_key || formatTs(row.generated_at) }}</div>
              </template>
            </el-table-column>
            <el-table-column label="生成时间" width="150">
              <template #default="{ row }">{{ formatTs(row.generated_at) }}</template>
            </el-table-column>
            <el-table-column label="新增告警" min-width="190">
              <template #default="{ row }">
                <div class="severity-line">
                  <span class="strong-name">{{ row.alert_count }} 条</span>
                  <el-tag v-if="row.critical_count" size="small" type="danger" effect="dark">严重 {{ row.critical_count }}</el-tag>
                  <el-tag v-if="row.high_count" size="small" type="danger">高危 {{ row.high_count }}</el-tag>
                  <el-tag v-if="row.middle_count" size="small" type="warning">中危 {{ row.middle_count }}</el-tag>
                  <el-tag v-if="row.low_count" size="small" type="info">低危 {{ row.low_count }}</el-tag>
                </div>
                <div class="sub-line">涉及服务器 {{ row.server_count }} 台</div>
              </template>
            </el-table-column>
            <el-table-column label="接收人" width="86" align="center">
              <template #default="{ row }">{{ row.recipient_count }} 人</template>
            </el-table-column>
            <el-table-column label="发送结果" width="176">
              <template #default="{ row }">
                <div class="stat-tags">
                  <el-tag v-if="row.record_sent" size="small" type="success">已发 {{ row.record_sent }}</el-tag>
                  <el-tag v-if="row.record_pending" size="small" type="warning">待发 {{ row.record_pending }}</el-tag>
                  <el-tag v-if="row.record_failed" size="small" type="danger">失败 {{ row.record_failed }}</el-tag>
                  <el-tag v-if="row.record_skipped" size="small" type="info">跳过 {{ row.record_skipped }}</el-tag>
                  <span v-if="!row.record_sent && !row.record_pending && !row.record_failed && !row.record_skipped" class="sub-line">-</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="105">
              <template #default="{ row }">
                <el-tag :type="eventStatusTag(row.status)" size="small" :effect="row.status === 'sent' ? 'dark' : 'plain'">{{ row.status_label || row.status }}</el-tag>
                <div v-if="row.status_note" class="sub-line ellipsis" :title="row.status_note">{{ row.status_note }}</div>
              </template>
            </el-table-column>
            <el-table-column label="触发方式" width="94" align="center">
              <template #default="{ row }"><el-tag size="small" type="info" effect="plain">{{ row.trigger_label || row.trigger_type }}</el-tag></template>
            </el-table-column>
            <el-table-column label="操作" width="150" fixed="right" align="center">
              <template #default="{ row }">
                <el-button link type="primary" size="small" :icon="View" @click="openEventDetail(row)">收件人</el-button>
                <el-button link type="primary" size="small" :icon="Tickets" @click="viewEventRecords(row)">记录</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-wrap" v-if="eventPage.total > 0">
            <el-pagination v-model:current-page="eventPage.page" v-model:page-size="eventPage.size" :total="eventPage.total"
              :page-sizes="[10, 20, 50, 100]" layout="total, sizes, prev, pager, next" background
              @size-change="searchEvents" @current-change="fetchEvents" />
          </div>
        </el-tab-pane>

        <!-- ═══════════ 发送规则 ═══════════ -->
        <el-tab-pane label="发送规则" name="rules">
          <div class="rules-layout">
            <div class="rules-main">
              <el-alert
                v-if="!rulesForm.enabled"
                title="自动发送总开关当前已关闭：到达发送时段仍会为新增未处置告警生成待发送记录，但不会实际发出短信，可在「发送记录」中手动发送。"
                type="info"
                :closable="false"
                show-icon
                class="rule-alert"
              />
              <el-alert
                v-else-if="!sms.configured || sms.decrypt_error"
                title="自动发送总开关已开启，但短信配置尚未完成（AccessKey/签名/模板）。系统仍只生成待发送记录，不会实际发送。"
                type="warning"
                :closable="false"
                show-icon
                class="rule-alert"
              />
              <el-alert
                v-else
                title="自动发送已开启：到达发送时段后会按规则生成汇总短信并实际发送。"
                type="success"
                :closable="false"
                show-icon
                class="rule-alert"
              />

              <el-form :model="rulesForm" label-width="150px" class="rules-form">
                <el-form-item label="自动发送开关">
                  <el-switch
                    v-model="rulesForm.enabled"
                    inline-prompt
                    active-text="开启"
                    inactive-text="关闭"
                    :disabled="!canEdit"
                  />
                  <span class="switch-hint">{{ rulesForm.enabled ? '开启后才会实际发送短信' : '当前关闭，仅生成待发送记录，可手动发送' }}</span>
                </el-form-item>

                <el-form-item label="每日发送次数">
                  <el-input-number v-model="rulesForm.daily_count" :min="1" :max="24" :disabled="!canEdit" />
                  <span class="switch-hint">每天最多 24 次；同一时段内同一接收人只生成一条汇总短信</span>
                </el-form-item>

                <el-form-item label="发送时段">
                  <div class="time-range">
                    <el-select v-model="rulesForm.start_hour" :disabled="!canEdit" style="width: 110px">
                      <el-option v-for="h in hourOptions" :key="'s' + h" :label="`${pad(h)}:00`" :value="h" />
                    </el-select>
                    <span>至</span>
                    <el-select v-model="rulesForm.end_hour" :disabled="!canEdit" style="width: 110px">
                      <el-option v-for="h in endHourOptions" :key="'e' + h" :label="`${pad(h)}:00`" :value="h" />
                    </el-select>
                    <span class="switch-hint">时段内均匀安排每日发送时间</span>
                  </div>
                  <div class="schedule-preview">
                    <span class="sub-label">预计发送时间：</span>
                    <el-tag v-for="t in schedulePreview" :key="t" size="small" effect="plain" type="primary" class="time-tag">{{ t }}</el-tag>
                  </div>
                </el-form-item>

                <el-form-item label="发送部门范围">
                  <el-tree-select
                    v-model="rulesForm.department_ids"
                    :data="deptTree"
                    :props="{ label: 'dwmc', value: 'id', children: 'children' }"
                    multiple
                    show-checkbox
                    check-strictly
                    filterable
                    clearable
                    collapse-tags
                    collapse-tags-tooltip
                    placeholder="不选择表示全校所有部门"
                    :disabled="!canEdit"
                    style="width: 100%"
                  />
                  <div class="field-tip">按服务器对应虚拟机的归属部门筛选；选择上级单位会自动包含其全部下级部门；不选择表示全校所有部门。</div>
                </el-form-item>

                <el-form-item label="接收人范围">
                  <div class="recipient-toggles">
                    <el-checkbox v-model="rulesForm.send_to_manager" :disabled="!canEdit">发送给管理员（关联信息系统管理员）</el-checkbox>
                    <el-checkbox v-model="rulesForm.send_to_owner" :disabled="!canEdit">发送给负责人（虚拟机负责人、信息系统负责人）</el-checkbox>
                  </div>
                  <div class="field-tip">同一个人在同一时段即使负责多台服务器/多个系统，也只生成并发送一条汇总短信。</div>
                </el-form-item>

                <el-form-item label="当前模板">
                  <div class="template-box">
                    <div class="template-code">模板 Code：<code>{{ rules.template_code || 'SMS_512842566' }}</code></div>
                    <el-input
                      v-model="rulesForm.template_content"
                      type="textarea"
                      :rows="3"
                      maxlength="500"
                      show-word-limit
                      placeholder="请输入短信模板内容"
                      :disabled="!canEdit"
                      style="margin-top: 6px"
                    />
                    <el-button link type="primary" size="small" :disabled="!canEdit" style="margin-top: 4px" @click="rulesForm.template_content = TEMPLATE_CONTENT">恢复默认模板内容</el-button>
                    <div class="field-tip">变量说明：${user}=接收人姓名，${vm}=服务器名称（多台时为“首台等N台”），${text}=告警数量摘要（如“新增3条告警(严重1/高危2)”），不发送具体告警详情；兼容旧变量 ${name}；模板内容需与阿里云短信控制台审核通过的模板保持一致。</div>
                  </div>
                </el-form-item>

                <el-form-item>
                  <el-button type="primary" :loading="rulesSaving" :disabled="!canEdit" @click="saveRules">保存规则</el-button>
                  <el-button @click="resetRulesForm">重置</el-button>
                  <span v-if="rules.last_slot" class="switch-hint">上次处理时段：{{ rules.last_slot }}</span>
                </el-form-item>
              </el-form>
            </div>

            <div class="rules-side">
              <div class="side-card">
                <div class="side-title">规则说明</div>
                <ul class="rule-list">
                  <li>只处理<strong>新增且未处置</strong>的椒图服务器安全告警；已进入发送事件的告警不会再次生成发送内容。</li>
                  <li>每个发送时段仅在存在新告警时创建新的发送内容；没有新告警不创建记录。</li>
                  <li>同一接收人同一时段的多台服务器、多条告警合并为一条短信，内容只汇总数量和风险等级，不含具体告警信息。</li>
                  <li>总开关关闭时仍会生成待发送记录，可在发送记录或事件收件人中点击“手动发送”；已发送记录不会重复发送。</li>
                  <li>接收人手机号优先取账号“移动电话”，其次“办公电话”；未配置有效手机号的记录会标记为“已跳过”。</li>
                  <li>短信内容模板：<code>{{ rules.template_code || 'SMS_512842566' }}</code>；短信凭据与签名在<a class="link-text" @click="$router.push('/sys/settings')">系统配置</a>中维护。</li>
                </ul>
              </div>
              <div class="side-card">
                <div class="side-title">当前状态</div>
                <div class="status-row"><span>短信凭据</span><el-tag :type="sms.configured && !sms.decrypt_error ? 'success' : 'warning'" size="small">{{ sms.configured && !sms.decrypt_error ? '已配置' : '未配置完整' }}</el-tag></div>
                <div class="status-row"><span>短信签名</span><span>{{ sms.sign_name || '-' }}</span></div>
                <div class="status-row"><span>自动发送</span><el-tag :type="rulesForm.enabled ? 'warning' : 'info'" size="small">{{ rulesForm.enabled ? '已开启' : '已关闭' }}</el-tag></div>
                <div class="status-row"><span>下次发送时段</span><span>{{ rules.next_send_at || '-' }}</span></div>
                <div class="status-row"><span>待生成新告警</span><span>{{ summary.unprocessed_alerts ?? 0 }} 条</span></div>
              </div>
            </div>
          </div>
        </el-tab-pane>
      </el-tabs>
    </div>

    <!-- 事件收件人对话框 -->
    <el-dialog v-model="eventDetail.visible" :title="`事件 #${eventDetail.event?.id || ''} 收件人 / 发送记录`" width="1120px" destroy-on-close top="6vh">
      <div v-loading="eventDetail.loading">
        <template v-if="eventDetail.event">
          <el-descriptions :column="4" border size="small" class="dialog-desc">
            <el-descriptions-item label="发送时段">{{ eventDetail.event.period_key || '-' }}</el-descriptions-item>
            <el-descriptions-item label="生成时间">{{ formatTs(eventDetail.event.generated_at) }}</el-descriptions-item>
            <el-descriptions-item label="新增告警">{{ eventDetail.event.alert_count }} 条（严重 {{ eventDetail.event.critical_count }} / 高危 {{ eventDetail.event.high_count }} / 中危 {{ eventDetail.event.middle_count }} / 低危 {{ eventDetail.event.low_count }}）</el-descriptions-item>
            <el-descriptions-item label="状态">
              <el-tag :type="eventStatusTag(eventDetail.event.status)" size="small">{{ eventDetail.event.status_label }}</el-tag>
              <span v-if="eventDetail.event.status_note" class="sub-inline">{{ eventDetail.event.status_note }}</span>
            </el-descriptions-item>
          </el-descriptions>
          <el-table :data="eventDetail.records" stripe size="small" v-loading="eventDetail.loading" max-height="440" style="margin-top: 12px">
            <template #empty><el-empty description="该事件没有匹配的接收人" :image-size="60" /></template>
            <el-table-column label="接收人" min-width="130">
              <template #default="{ row }">
                <div class="strong-name">{{ row.user_name }}<span v-if="row.user_gh" class="sub-inline">({{ row.user_gh }})</span></div>
                <div class="sub-line">{{ row.department_name || '-' }}</div>
              </template>
            </el-table-column>
            <el-table-column prop="role_type" label="角色" width="82" />
            <el-table-column prop="mobile" label="手机号" width="115" />
            <el-table-column label="服务器" min-width="170" show-overflow-tooltip>
              <template #default="{ row }">{{ row.server_names || '-' }}</template>
            </el-table-column>
            <el-table-column label="告警数" width="130">
              <template #default="{ row }">
                <span>{{ row.alert_count }} 条</span>
                <span class="sub-inline">严重{{ row.critical_count }}/高危{{ row.high_count }}</span>
              </template>
            </el-table-column>
            <el-table-column label="短信内容" min-width="250" show-overflow-tooltip>
              <template #default="{ row }">{{ row.content_preview }}</template>
            </el-table-column>
            <el-table-column label="状态" width="105">
              <template #default="{ row }">
                <el-tag :type="recordStatusTag(row.status)" size="small">{{ row.status_label }}</el-tag>
                <div v-if="row.status_reason" class="sub-line">{{ row.status_reason }}</div>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="140" fixed="right" align="center">
              <template #default="{ row }">
                <el-button link type="primary" size="small" :icon="View" @click="openRecordDetail(row)">详情</el-button>
                <el-button
                  v-if="row.status === 'pending' || row.status === 'failed'"
                  link
                  type="success"
                  size="small"
                  :icon="Promotion"
                  :loading="sendingId === row.id"
                  :disabled="!canEdit || !row.mobile"
                  @click="doManualSend(row, true)"
                >手动发送</el-button>
              </template>
            </el-table-column>
          </el-table>
        </template>
      </div>
    </el-dialog>

    <!-- 发送记录详情 -->
    <el-dialog v-model="recordDetail.visible" title="告警短信发送记录详情" width="760px" destroy-on-close>
      <template v-if="recordDetail.row">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="接收人">{{ recordDetail.row.user_name || '-' }}<span v-if="recordDetail.row.user_gh">({{ recordDetail.row.user_gh }})</span></el-descriptions-item>
          <el-descriptions-item label="角色">{{ recordDetail.row.role_type || '-' }}</el-descriptions-item>
          <el-descriptions-item label="手机号">{{ recordDetail.row.mobile || '-' }}</el-descriptions-item>
          <el-descriptions-item label="所属部门">{{ recordDetail.row.department_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="关联事件">#{{ recordDetail.row.event_id }} · {{ recordDetail.row.period_key || '-' }}</el-descriptions-item>
          <el-descriptions-item label="生成时间">{{ formatTs(recordDetail.row.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="服务器（{{ recordDetail.row.server_count }} 台）" :span="2">
            <div class="break-text">{{ recordDetail.row.server_names || '-' }}</div>
          </el-descriptions-item>
          <el-descriptions-item label="新增告警">{{ recordDetail.row.alert_count }} 条（严重 {{ recordDetail.row.critical_count }} / 高危 {{ recordDetail.row.high_count }} / 中危 {{ recordDetail.row.middle_count }} / 低危 {{ recordDetail.row.low_count }}）</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag :type="recordStatusTag(recordDetail.row.status)" size="small">{{ recordDetail.row.status_label }}</el-tag>
            <span class="sub-inline">{{ recordDetail.row.status_reason || '' }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="触发方式">{{ recordDetail.row.trigger_label || '-' }}</el-descriptions-item>
          <el-descriptions-item label="发送时间">{{ formatTs(recordDetail.row.sent_at) }}</el-descriptions-item>
          <el-descriptions-item label="RequestId" :span="2">{{ recordDetail.row.request_id || '-' }}</el-descriptions-item>
          <el-descriptions-item label="BizId" :span="2">{{ recordDetail.row.biz_id || '-' }}</el-descriptions-item>
          <el-descriptions-item v-if="recordDetail.row.error_message" label="错误信息" :span="2">
            <span class="error-text break-text">{{ recordDetail.row.error_message }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="模板参数" :span="2">
            user={{ recordDetail.row.template_user }}，vm={{ recordDetail.row.template_vm || recordDetail.row.template_name }}，text={{ recordDetail.row.template_text }}
          </el-descriptions-item>
          <el-descriptions-item label="短信内容预览" :span="2">
            <div class="sms-preview">{{ recordDetail.row.content_preview || '-' }}</div>
          </el-descriptions-item>
        </el-descriptions>
        <div class="dialog-actions" v-if="recordDetail.row.status === 'pending' || recordDetail.row.status === 'failed'">
          <el-button
            type="success"
            :icon="Promotion"
            :loading="sendingId === recordDetail.row.id"
            :disabled="!canEdit || !recordDetail.row.mobile"
            @click="doManualSend(recordDetail.row, false)"
          >手动发送短信</el-button>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Refresh, Search, View, Setting, Bell, Warning, Clock, CircleCheck, Timer,
  Tickets, Promotion,
} from '@element-plus/icons-vue'
import api from '@/api'
import { useAuthStore } from '@/store/auth'
import { getDepartmentTree } from '@/api/departments'

const authStore = useAuthStore()
const TEMPLATE_CONTENT = '管理员${user}您好，您管理的${vm}服务器，收到告警信息：${text}。请尽快处理，详细信息请登录信息资产管理系统查看。'
const activeTab = ref('records')

const loadingOverview = ref(false)
const loadingRecords = ref(false)
const loadingEvents = ref(false)
const summary = ref({})
const rules = ref({})
const sms = ref({})
const deptTree = ref([])
const canEdit = computed(() => authStore.can('alert_sms', 'edit'))

const recordFilters = reactive({ status: '', search: '', event_id: null })
const recordPage = reactive({ items: [], total: 0, page: 1, size: 20 })
const eventFilters = reactive({ status: '' })
const eventPage = reactive({ items: [], total: 0, page: 1, size: 20 })
const sendingId = ref(null)

const rulesForm = reactive({
  enabled: false,
  daily_count: 3,
  start_hour: 8,
  end_hour: 20,
  department_ids: [],
  send_to_manager: true,
  send_to_owner: true,
  template_content: TEMPLATE_CONTENT,
})
const rulesSaving = ref(false)

const eventDetail = reactive({ visible: false, loading: false, event: null, records: [] })
const recordDetail = reactive({ visible: false, row: null })

const hourOptions = Array.from({ length: 23 }, (_, i) => i)
const endHourOptions = Array.from({ length: 23 }, (_, i) => i + 1)

function pad(n) { return String(n).padStart(2, '0') }
function formatTs(val) {
  if (!val) return '-'
  const d = new Date(val)
  if (Number.isNaN(d.getTime())) return String(val)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}
function recordStatusTag(status) {
  if (status === 'sent') return 'success'
  if (status === 'failed') return 'danger'
  if (status === 'pending') return 'warning'
  return 'info'
}
function eventStatusTag(status) {
  if (status === 'sent') return 'success'
  if (status === 'failed') return 'danger'
  if (status === 'partial') return 'warning'
  if (status === 'pending') return 'warning'
  return 'info'
}
function errText(e, fallback) {
  const detail = e?.response?.data?.detail
  return typeof detail === 'string' && detail ? detail : fallback
}
function showActionError(e, fallback) {
  // 5xx 已由全局拦截器统一提示，这里仅补充 4xx 业务错误提示，避免重复
  const status = e?.response?.status
  if (status && status >= 500) return
  ElMessage.error(errText(e, fallback))
}

const schedulePreview = computed(() => {
  const count = Math.max(1, Math.min(24, Number(rulesForm.daily_count) || 1))
  const start = Number(rulesForm.start_hour)
  const end = Number(rulesForm.end_hour)
  const span = (end - start) * 60
  if (!(span > 0)) return []
  const out = []
  for (let i = 0; i < count; i++) {
    const minute = Math.max(0, Math.min(23 * 60 + 59, start * 60 + Math.round((i + 1) * span / count)))
    out.push(`${pad(Math.floor(minute / 60))}:${pad(minute % 60)}`)
  }
  return out
})

function syncRulesForm(src) {
  const r = src || {}
  rulesForm.enabled = !!r.enabled
  rulesForm.daily_count = r.daily_count ?? 3
  rulesForm.start_hour = r.start_hour ?? 8
  rulesForm.end_hour = r.end_hour ?? 20
  rulesForm.department_ids = Array.isArray(r.department_ids) ? [...r.department_ids] : []
  rulesForm.send_to_manager = r.send_to_manager !== false
  rulesForm.send_to_owner = r.send_to_owner !== false
  rulesForm.template_content = r.template_content || TEMPLATE_CONTENT
}
function resetRulesForm() {
  syncRulesForm(rules.value)
  ElMessage.info('已恢复为当前已保存的规则')
}

async function fetchOverview() {
  loadingOverview.value = true
  try {
    const { data } = await api.get('/ops/alert-sms/overview')
    summary.value = data.summary || {}
    rules.value = data.rules || {}
    sms.value = data.sms || {}
    syncRulesForm(rules.value)
  } catch (e) {
    showActionError(e, '加载告警短信概览失败')
  } finally {
    loadingOverview.value = false
  }
}

async function fetchRecords() {
  loadingRecords.value = true
  try {
    const params = {
      page: recordPage.page, size: recordPage.size,
      status: recordFilters.status || '', search: recordFilters.search || '',
    }
    if (recordFilters.event_id) params.event_id = recordFilters.event_id
    const { data } = await api.get('/ops/alert-sms/records', { params })
    recordPage.items = data.items || []
    recordPage.total = data.total || 0
  } catch (e) {
    showActionError(e, '加载发送记录失败')
  } finally {
    loadingRecords.value = false
  }
}
function searchRecords() { recordPage.page = 1; fetchRecords() }
function resetRecordFilters() {
  recordFilters.status = ''
  recordFilters.search = ''
  recordFilters.event_id = null
  searchRecords()
}
function clearRecordEvent() { recordFilters.event_id = null; searchRecords() }
function switchRecords(status) {
  activeTab.value = 'records'
  recordFilters.status = status || ''
  searchRecords()
}

async function fetchEvents() {
  loadingEvents.value = true
  try {
    const { data } = await api.get('/ops/alert-sms/events', {
      params: { page: eventPage.page, size: eventPage.size, status: eventFilters.status || '' },
    })
    eventPage.items = data.items || []
    eventPage.total = data.total || 0
  } catch (e) {
    showActionError(e, '加载发送事件失败')
  } finally {
    loadingEvents.value = false
  }
}
function searchEvents() { eventPage.page = 1; fetchEvents() }
function resetEventFilters() { eventFilters.status = ''; searchEvents() }

function viewEventRecords(row) {
  activeTab.value = 'records'
  recordFilters.status = ''
  recordFilters.search = ''
  recordFilters.event_id = row.id
  searchRecords()
}

async function openEventDetail(row) {
  eventDetail.visible = true
  eventDetail.loading = true
  eventDetail.event = null
  eventDetail.records = []
  try {
    const { data } = await api.get(`/ops/alert-sms/events/${row.id}`)
    eventDetail.event = data.event || null
    eventDetail.records = data.records || []
  } catch (e) {
    showActionError(e, '加载事件收件人失败')
  } finally {
    eventDetail.loading = false
  }
}
async function reloadEventDetail() {
  if (!eventDetail.event?.id) return
  try {
    const { data } = await api.get(`/ops/alert-sms/events/${eventDetail.event.id}`)
    eventDetail.event = data.event || null
    eventDetail.records = data.records || []
  } catch { /* ignore */ }
}

function openRecordDetail(row) {
  recordDetail.row = { ...row }
  recordDetail.visible = true
}

async function doManualSend(row, fromEvent) {
  if (!row?.id) return
  if (row.status === 'sent') {
    ElMessage.info('该记录已发送，不会重复发送')
    return
  }
  try {
    await ElMessageBox.confirm(
      `确定向 ${row.user_name || '接收人'}（${row.mobile || '未配置手机号'}）手动发送这条告警短信吗？`,
      '手动发送告警短信',
      { type: 'warning', confirmButtonText: '发送', cancelButtonText: '取消' },
    )
  } catch { return }
  sendingId.value = row.id
  try {
    const { data } = await api.post(`/ops/alert-sms/records/${row.id}/send`)
    ElMessage.success(data.message || '短信已发送')
    if (recordDetail.visible && recordDetail.row?.id === row.id) recordDetail.row = { ...data.record }
    await Promise.all([fetchOverview(), fetchRecords(), fetchEvents()])
    if (fromEvent) await reloadEventDetail()
  } catch (e) {
    showActionError(e, '短信发送失败')
    await Promise.all([fetchRecords(), fetchEvents()])
    if (fromEvent) await reloadEventDetail()
    if (recordDetail.visible) {
      try {
        const { data } = await api.get(`/ops/alert-sms/records/${row.id}`)
        recordDetail.row = data
      } catch { /* ignore */ }
    }
  } finally {
    sendingId.value = null
  }
}

async function saveRules() {
  if (!rulesForm.enabled && !rulesForm.send_to_manager && !rulesForm.send_to_owner) {
    // 允许保存（仅生成事件无接收人），这里仅提示用户
  }
  if (rulesForm.end_hour <= rulesForm.start_hour) {
    ElMessage.warning('发送结束时段必须晚于开始时段')
    return
  }
  if (rulesForm.daily_count < 1 || rulesForm.daily_count > 24) {
    ElMessage.warning('每日发送次数需在 1-24 之间')
    return
  }
  if (!(rulesForm.template_content || '').trim()) {
    ElMessage.warning('短信模板内容不能为空')
    return
  }
  const enabling = !rules.value.enabled && rulesForm.enabled
  if (enabling) {
    try {
      await ElMessageBox.confirm(
        '开启自动发送后，到达发送时段将真实调用阿里云短信接口并产生费用。确定开启自动发送吗？',
        '开启自动发送',
        { type: 'warning', confirmButtonText: '确定开启', cancelButtonText: '取消' },
      )
    } catch { return }
  }
  rulesSaving.value = true
  try {
    const { data } = await api.put('/ops/alert-sms/rules', { ...rulesForm })
    rules.value = data.rules || rules.value
    syncRulesForm(rules.value)
    ElMessage.success(data.message || '发送规则已保存')
    await fetchOverview()
  } catch (e) {
    showActionError(e, '保存发送规则失败')
  } finally {
    rulesSaving.value = false
  }
}

async function refreshAll() {
  await fetchOverview()
  if (activeTab.value === 'events') await fetchEvents()
  else if (activeTab.value === 'rules') { /* overview already refreshed */ }
  else await fetchRecords()
  if (activeTab.value === 'records' && recordPage.items.length === 0 && recordPage.total > 0) fetchRecords()
}

watch(activeTab, (tab) => {
  if (tab === 'records' && recordPage.items.length === 0) fetchRecords()
  else if (tab === 'events' && eventPage.items.length === 0) fetchEvents()
})

onMounted(async () => {
  fetchOverview()
  fetchRecords()
  fetchEvents()
  try {
    deptTree.value = await getDepartmentTree(true)
  } catch { /* 下拉加载失败不影响其他功能 */ }
})
</script>

<style scoped>
.alert-sms-page { max-width: 1520px; }
.page-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 14px; gap: 12px; }
.page-header h2 { margin: 0; font-size: 20px; font-weight: 700; color: var(--color-text); }
.page-desc { margin: 4px 0 0; font-size: 13px; color: var(--color-text-muted); }
.header-actions { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }

.summary-row { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 10px; margin-bottom: 14px; }
.summary-card {
  display: flex; align-items: center; gap: 10px; padding: 10px 12px; cursor: pointer;
  background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 10px;
  transition: all .2s; min-width: 0;
}
.summary-card:hover { transform: translateY(-1px); box-shadow: 0 6px 16px rgba(15, 23, 42, .06); border-color: var(--color-primary); }
.summary-card.danger { border-color: rgba(239, 68, 68, .2); }
.summary-card.warning { border-color: rgba(245, 158, 11, .25); }
.summary-card.success { border-color: rgba(16, 185, 129, .2); }
.summary-icon { width: 32px; height: 32px; border-radius: 9px; display: flex; align-items: center; justify-content: center; flex-shrink: 0; }
.summary-icon.all { background: rgba(99, 102, 241, .12); color: #6366f1; }
.summary-icon.primary { background: rgba(15, 118, 110, .12); color: #0f766e; }
.summary-icon.danger { background: rgba(239, 68, 68, .12); color: #ef4444; }
.summary-icon.warning { background: rgba(245, 158, 11, .14); color: #d97706; }
.summary-icon.success { background: rgba(16, 185, 129, .12); color: #059669; }
.summary-info { min-width: 0; }
.summary-value { font-size: 20px; font-weight: 800; line-height: 1.15; color: var(--color-text); }
.summary-label { font-size: 11px; color: var(--color-text-secondary); margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.table-card { background: var(--color-bg-card); border: 1px solid var(--color-border); border-radius: 12px; padding: 10px 14px 14px; }
.ops-tabs :deep(.el-tabs__header) { margin-bottom: 12px; }
.filter-bar { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; flex-wrap: wrap; }
.total-hint { margin-left: auto; font-size: 13px; color: var(--color-text-muted); white-space: nowrap; }
.pagination-wrap { display: flex; justify-content: center; margin-top: 14px; }

.strong-name { font-weight: 600; color: var(--color-text); }
.sub-line { font-size: 11px; color: #909399; margin-top: 2px; line-height: 1.4; word-break: break-all; }
.sub-inline { font-size: 11px; color: #909399; margin-left: 3px; }
.ellipsis { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.error-text { color: #ef4444; }
.text-muted { color: var(--color-text-muted); font-size: 12px; }
.action-icons { display: inline-flex; align-items: center; gap: 4px; }
.action-icons .el-button { margin-left: 0; }
.severity-line { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; margin-top: 3px; }
.stat-tags { display: flex; flex-wrap: wrap; gap: 4px; }

.rules-layout { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 16px; align-items: start; }
.rules-main { min-width: 0; }
.rules-side { display: flex; flex-direction: column; gap: 12px; }
.rule-alert { margin-bottom: 14px; }
.rules-form { margin-top: 4px; }
.switch-hint { margin-left: 10px; font-size: 12px; color: #909399; line-height: 1.5; }
.time-range { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.schedule-preview { margin-top: 8px; display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.sub-label { font-size: 12px; color: #909399; }
.time-tag { margin-right: 2px; }
.field-tip { font-size: 12px; color: #909399; margin-top: 4px; line-height: 1.5; width: 100%; }
.recipient-toggles { display: flex; flex-direction: column; gap: 2px; }
.template-box { width: 100%; background: #f5f7fa; border: 1px solid #e4e7ed; border-radius: 8px; padding: 10px 12px; }
.template-code { font-size: 12px; color: #606266; margin-bottom: 4px; }
.template-content { font-size: 13px; color: #303133; line-height: 1.6; }
code { background: rgba(99, 102, 241, .08); color: #4338ca; padding: 1px 5px; border-radius: 4px; font-size: 12px; }
.side-card { background: #fafbfc; border: 1px solid var(--color-border); border-radius: 10px; padding: 12px 14px; }
.side-title { font-weight: 700; font-size: 14px; margin-bottom: 8px; color: var(--color-text); }
.rule-list { margin: 0; padding-left: 18px; font-size: 12px; color: #606266; line-height: 1.85; }
.rule-list li { margin-bottom: 4px; }
.link-text { color: var(--color-primary); cursor: pointer; }
.status-row { display: flex; justify-content: space-between; align-items: center; gap: 8px; padding: 6px 0; font-size: 12px; color: #606266; border-bottom: 1px dashed #ebeef5; }
.status-row:last-child { border-bottom: none; }

.dialog-desc { margin-bottom: 6px; }
.dialog-actions { margin-top: 14px; display: flex; gap: 8px; }
.break-text { word-break: break-all; line-height: 1.6; }
.sms-preview { background: #f5f7fa; border-radius: 6px; padding: 8px 10px; line-height: 1.6; color: #303133; }

@media (max-width: 1200px) {
  .summary-row { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .rules-layout { grid-template-columns: 1fr; }
}
@media (max-width: 700px) {
  .summary-row { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .page-header { flex-direction: column; }
  .filter-bar :deep(.el-input), .filter-bar :deep(.el-select) { width: 100% !important; }
  .total-hint { margin-left: 0; width: 100%; }
  .rules-form :deep(.el-form-item__content) { flex-wrap: wrap; }
  .switch-hint { margin-left: 0; width: 100%; }
}
</style>
