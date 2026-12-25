<template>
  <router-view />
</template>

<script setup>
</script>

<style>
/* ═══════════════════════════════════════════
   全局设计 Token — OmniView Design System
   ═══════════════════════════════════════════ */
:root {
  /* 主色调 */
  --color-primary: #0f766e;
  --color-primary-light: #14b8a6;
  --color-primary-dark: #0b4f4a;
  --color-primary-bg: #f0fdfa;

  /* 语义色 */
  --color-success: #059669;
  --color-success-light: #14b8a6;
  --color-success-bg: #ecfdf5;
  --color-warning: #b45309;
  --color-warning-light: #f59e0b;
  --color-warning-bg: #fffbeb;
  --color-danger: #e11d48;
  --color-danger-light: #fb7185;
  --color-danger-bg: #fef2f2;
  --color-info: #2563eb;

  /* 中性色 */
  --color-bg: #f3f5f9;
  --color-bg-card: #ffffff;
  --color-text: #0f172a;
  --color-text-secondary: #64748b;
  --color-text-muted: #94a3b8;
  --color-border: #e2e8f0;
  --color-border-light: #f1f5f9;

  /* 侧边栏 */
  --sidebar-bg: #0b1220;
  --sidebar-bg-hover: rgba(255,255,255,0.06);
  --sidebar-bg-active: rgba(20,184,166,0.16);
  --sidebar-text: #94a3b8;
  --sidebar-text-active: #f8fafc;
  --sidebar-width: 232px;
  --sidebar-collapsed: 64px;

  /* 阴影 */
  --shadow-sm: 0 1px 2px rgba(0,0,0,0.04);
  --shadow-md: 0 4px 12px rgba(0,0,0,0.06);
  --shadow-lg: 0 12px 32px rgba(0,0,0,0.08);
  --shadow-card: 0 1px 2px rgba(15, 23, 42, 0.04), 0 2px 8px rgba(15, 23, 42, 0.04);

  /* 圆角 */
  --radius-sm: 8px;
  --radius-md: 12px;
  --radius-lg: 18px;

  /* 间距 */
  --gap-xs: 8px;
  --gap-sm: 12px;
  --gap-md: 16px;
  --gap-lg: 24px;
  --gap-xl: 32px;

  /* 过渡 */
  --transition-fast: 0.15s ease;
  --transition-normal: 0.25s ease;
}

/* ═══════════════════════════════════════════
   全局基础样式
   ═══════════════════════════════════════════ */
body {
  margin: 0;
  font-family: 'Inter', 'Helvetica Neue', 'PingFang SC', 'Microsoft YaHei', sans-serif;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
  background: var(--color-bg);
  color: var(--color-text);
  font-size: 14px;
  line-height: 1.6;
}

#app {
  height: 100vh;
}

/* ═══════════════════════════════════════════
   Element Plus 全局覆盖
   ═══════════════════════════════════════════ */

/* 主题色覆盖 */
:root {
  --el-color-primary: var(--color-primary);
  --el-color-primary-light-3: var(--color-primary-light);
  --el-color-primary-dark-2: var(--color-primary-dark);
  --el-color-success: var(--color-success);
  --el-color-warning: var(--color-warning);
  --el-color-danger: var(--color-danger);
}

/* 卡片 */
.el-card {
  border-radius: var(--radius-md) !important;
  border: 1px solid var(--color-border) !important;
  box-shadow: var(--shadow-card) !important;
  transition: box-shadow var(--transition-normal);
}
.el-card:hover {
  box-shadow: var(--shadow-md) !important;
}

/* 表格 */
.el-table {
  --el-table-border-color: var(--color-border-light);
  --el-table-header-bg-color: #f8fafc;
  --el-table-row-hover-bg-color: #f1f5f9;
  border-radius: var(--radius-md);
  overflow: hidden;
}
.el-table th.el-table__cell {
  background: #f8fafc;
  color: var(--color-text-secondary);
  font-weight: 600;
  font-size: 13px;
  border-bottom: 2px solid var(--color-border);
}
.el-table .el-table__row:hover > td {
  background: #f8fafc !important;
}

/* 按钮 */
.el-button--primary {
  --el-button-bg-color: var(--color-primary);
  --el-button-border-color: var(--color-primary);
  --el-button-hover-bg-color: var(--color-primary-light);
  --el-button-hover-border-color: var(--color-primary-light);
  border-radius: var(--radius-sm);
  font-weight: 500;
  transition: all var(--transition-fast);
}
.el-button {
  border-radius: var(--radius-sm);
  transition: all var(--transition-fast);
}

/* 输入框 */
.el-input__wrapper {
  border-radius: var(--radius-sm) !important;
  box-shadow: none !important;
  border: 1px solid var(--color-border);
  transition: border-color var(--transition-fast), box-shadow var(--transition-fast);
}
.el-input__wrapper:hover {
  border-color: var(--color-primary-light);
}
.el-input__wrapper.is-focus {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px rgba(99,102,241,0.1) !important;
}

/* 下拉菜单 */
.el-dropdown-menu {
  border-radius: var(--radius-md);
  border: 1px solid var(--color-border);
  box-shadow: var(--shadow-lg);
  padding: 4px;
}

/* 标签 */
.el-tag {
  border-radius: 4px;
  font-weight: 500;
}

/* 对话框 */
.el-dialog {
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-lg);
}

/* 分页 */
.el-pagination {
  --el-pagination-button-bg-color: var(--color-bg-card);
}

/* 菜单（侧边栏内） */
.el-menu {
  border-right: none !important;
}
.el-menu-item {
  margin: 2px 8px;
  border-radius: var(--radius-sm);
  transition: all var(--transition-fast);
}
.el-menu-item:hover {
  background: var(--sidebar-bg-hover) !important;
}
.el-menu-item.is-active {
  background: var(--sidebar-bg-active) !important;
  color: var(--sidebar-text-active) !important;
}

/* 空状态 */
.el-empty__description {
  color: var(--color-text-muted);
}

/* 日期选择器 */
.el-date-editor .el-range-input {
  font-size: 13px;
}

/* 页面过渡 */
.fade-page-enter-active,
.fade-page-leave-active {
  transition: opacity 0.25s ease, transform 0.25s ease;
}
.fade-page-enter-from {
  opacity: 0;
  transform: translateY(10px);
}
.fade-page-leave-to {
  opacity: 0;
  transform: translateY(-10px);
}

/* 滚动条 */
::-webkit-scrollbar {
  width: 6px;
  height: 6px;
}
::-webkit-scrollbar-track {
  background: transparent;
}
::-webkit-scrollbar-thumb {
  background: #cbd5e1;
  border-radius: 3px;
}
::-webkit-scrollbar-thumb:hover {
  background: #94a3b8;
}


/* ═══════════════════════════════════════════
   MeetingHub 风格设计系统（全局 Element Plus 皮肤）
   ═══════════════════════════════════════════ */
:root {
  --brand: #0f766e;
  --brand-bright: #14b8a6;
  --brand-deep: #0b4f4a;
  --brand-soft: #ccfbf1;
  --brand-faint: #f0fdfa;
  --mh-bg: #f3f5f9;
  --mh-surface: #ffffff;
  --mh-soft: #f8fafc;
  --mh-ink: #0f172a;
  --mh-ink-soft: #334155;
  --mh-muted: #64748b;
  --mh-muted-light: #94a3b8;
  --mh-line: #e2e8f0;
  --mh-line-strong: #cbd5e1;
  --mh-danger: #e11d48;
  --mh-success: #059669;
  --mh-warning: #b45309;
  --mh-info: #2563eb;
  --shadow-mh-sm: 0 1px 2px rgba(15, 23, 42, 0.04), 0 1px 3px rgba(15, 23, 42, 0.04);
  --shadow-mh-md: 0 10px 30px -18px rgba(15, 23, 42, 0.25), 0 2px 8px rgba(15, 23, 42, 0.04);
  --shadow-mh-lg: 0 24px 70px -30px rgba(15, 23, 42, 0.35);

  /* Element Plus 主色与语义色 */
  --el-color-primary: #0f766e;
  --el-color-primary-light-3: #14b8a6;
  --el-color-primary-light-5: #5cc8bf;
  --el-color-primary-light-7: #9fded8;
  --el-color-primary-light-8: #c2ebe7;
  --el-color-primary-light-9: #e6f5f4;
  --el-color-primary-dark-2: #0b4f4a;
  --el-color-success: #059669;
  --el-color-success-light-3: #2fb37f;
  --el-color-success-light-5: #74d0ad;
  --el-color-success-light-7: #b3e5d0;
  --el-color-success-light-8: #d0f0e2;
  --el-color-success-light-9: #e6f8f0;
  --el-color-success-dark-2: #047857;
  --el-color-warning: #b45309;
  --el-color-warning-light-3: #c77b3a;
  --el-color-warning-light-5: #d9a275;
  --el-color-warning-light-7: #e9c9b0;
  --el-color-warning-light-8: #f2ddd0;
  --el-color-warning-light-9: #fbf4ee;
  --el-color-warning-dark-2: #92400e;
  --el-color-danger: #e11d48;
  --el-color-danger-light-3: #e85f7d;
  --el-color-danger-light-5: #ee8ba0;
  --el-color-danger-light-7: #f5b8c4;
  --el-color-danger-light-8: #f9d0d9;
  --el-color-danger-light-9: #fdf0f3;
  --el-color-danger-dark-2: #be123c;
  --el-color-info: #2563eb;
  --el-color-info-light-3: #6390f1;
  --el-color-info-light-5: #92b1f6;
  --el-color-info-light-7: #c1d3fb;
  --el-color-info-light-8: #d6e2fc;
  --el-color-info-light-9: #eef4ff;
  --el-color-info-dark-2: #1d4ed8;
  --el-border-radius-base: 9px;
  --el-border-radius-small: 7px;
  --el-font-family: "Segoe UI", "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Hiragino Sans GB", "Noto Sans SC", sans-serif;
}

html { -webkit-text-size-adjust: 100%; }
body {
  font-family: var(--el-font-family) !important;
  background: var(--color-bg);
  color: var(--color-text);
  -webkit-font-smoothing: antialiased;
}
::selection { background: #99f6e4; color: #042f2e; }

/* 卡片 */
.el-card {
  border-radius: 14px !important;
  border: 1px solid var(--mh-line) !important;
  box-shadow: var(--shadow-mh-sm) !important;
  transition: box-shadow .2s ease, border-color .2s ease;
}
.el-card:hover { box-shadow: var(--shadow-mh-md) !important; }
.el-card__header { border-bottom: 1px solid var(--mh-line) !important; font-weight: 650; color: var(--mh-ink); padding: 14px 18px !important; }
.el-card__body { padding: 16px 18px !important; }

/* 按钮 */
.el-button {
  border-radius: 9px;
  font-weight: 600;
  transition: all .15s ease;
  box-shadow: 0 1px 1px rgba(15, 23, 42, .02);
}
.el-button--primary { --el-button-bg-color: #0f766e; --el-button-border-color: #0f766e; --el-button-hover-bg-color: #14b8a6; --el-button-hover-border-color: #14b8a6; --el-button-active-bg-color: #0b4f4a; --el-button-active-border-color: #0b4f4a; }
.el-button--success { --el-button-bg-color: #059669; --el-button-border-color: #059669; --el-button-hover-bg-color: #10a37a; --el-button-hover-border-color: #10a37a; }
.el-button--warning { --el-button-bg-color: #b45309; --el-button-border-color: #b45309; --el-button-hover-bg-color: #d97706; --el-button-hover-border-color: #d97706; }
.el-button--danger { --el-button-bg-color: #e11d48; --el-button-border-color: #e11d48; --el-button-hover-bg-color: #f43f5e; --el-button-hover-border-color: #f43f5e; }
.el-button.is-link { box-shadow: none; font-weight: 600; }

/* 输入 / 选择 */
.el-input__wrapper, .el-textarea__inner, .el-select__wrapper {
  border-radius: 9px !important;
  box-shadow: 0 0 0 1px var(--mh-line) inset !important;
  transition: box-shadow .15s ease;
}
.el-input__wrapper:hover, .el-textarea__inner:hover, .el-select__wrapper:hover { box-shadow: 0 0 0 1px var(--mh-line-strong) inset !important; }
.el-input__wrapper.is-focus, .el-textarea__inner:focus, .el-select__wrapper.is-focused { box-shadow: 0 0 0 1px var(--brand) inset, 0 0 0 3px rgba(15,118,110,.12) !important; }
.el-form-item__label { color: var(--mh-ink-soft); font-weight: 600; }

/* 表格 */
.el-table {
  --el-table-border-color: #edf2f7;
  --el-table-header-bg-color: #f8fafc;
  --el-table-row-hover-bg-color: #f1f7f6;
  border-radius: 12px;
  overflow: hidden;
}
.el-table th.el-table__cell { background: #f8fafc; color: var(--mh-muted); font-weight: 650; font-size: 12.5px; border-bottom: 1px solid var(--mh-line); }
.el-table td.el-table__cell { color: var(--mh-ink-soft); }
.el-table .el-table__row:hover > td { background: #f1f7f6 !important; }

/* 标签 */
.el-tag { border-radius: 6px; font-weight: 600; }

/* 对话框 / 抽屉 / 消息框 */
.el-dialog { border-radius: 16px; box-shadow: var(--shadow-mh-lg); overflow: hidden; }
.el-dialog__header { border-bottom: 1px solid var(--mh-line); padding: 16px 20px; margin-right: 0; }
.el-dialog__title { font-weight: 650; color: var(--mh-ink); }
.el-dialog__body { padding: 18px 20px; }
.el-dialog__footer { padding: 12px 20px 16px; border-top: 1px solid var(--mh-line); }
.el-message-box { border-radius: 14px; box-shadow: var(--shadow-mh-lg); }
.el-dropdown-menu, .el-select-dropdown, .el-picker-panel { border-radius: 12px; box-shadow: var(--shadow-mh-lg); }
.el-message { border-radius: 10px; box-shadow: var(--shadow-mh-md); }

/* 分页 / 标签页 / 描述列表 */
.el-pagination { --el-pagination-button-bg-color: #fff; }
.el-tabs__item { font-weight: 600; }
.el-descriptions__label { color: var(--mh-muted) !important; }

/* 菜单（侧边栏） */
.el-menu { border-right: none !important; }
.el-menu-item { margin: 2px 8px; border-radius: 8px; transition: all .15s ease; }
.el-menu-item:hover { background: var(--sidebar-bg-hover) !important; }
.el-menu-item.is-active { background: var(--sidebar-bg-active) !important; color: var(--sidebar-text-active) !important; }
.el-sub-menu__title { border-radius: 8px; margin: 2px 8px; }
.el-sub-menu__title:hover { background: var(--sidebar-bg-hover) !important; }

/* 通用页面布局 */
.page-header { flex-wrap: wrap; gap: 10px; }
.page-header h2 { color: var(--mh-ink); }
.filter-bar { flex-wrap: wrap; }
.table-card { overflow-x: auto; }

/* 页面切换过渡（更柔和） */
.fade-page-enter-active, .fade-page-leave-active { transition: opacity .18s ease, transform .18s ease; }

/* ═══════════════════════════════════════════
   移动端 / 平板原生响应式适配
   ═══════════════════════════════════════════ */
@media (max-width: 960px) {
  .main-content { overflow-x: hidden; }
  .el-dialog { max-width: calc(100vw - 24px); }
  .el-message-box { max-width: calc(100vw - 24px); }
}

@media (max-width: 700px) {
  body { font-size: 13.5px; }
  .main-content .page-header h2,
  .main-content h2 { font-size: 18px !important; }

  /* 弹窗：移动端底部面板风格（借鉴 MeetingHub） */
  .el-overlay-dialog { display: flex; align-items: flex-end; padding: 0; }
  .el-dialog {
    width: 100% !important;
    max-width: 100vw !important;
    margin: 0 !important;
    border-radius: 18px 18px 0 0 !important;
    max-height: 92dvh;
    display: flex;
    flex-direction: column;
  }
  .el-dialog__header { padding: 14px 16px; flex-shrink: 0; }
  .el-dialog__body { padding: 14px 16px; overflow-y: auto; flex: 1; min-height: 0; }
  .el-dialog__footer { padding: 10px 16px 14px; flex-shrink: 0; }
  .el-dialog .el-col, .el-drawer .el-col { flex: 0 0 100% !important; max-width: 100% !important; }
  .el-message-box { width: calc(100vw - 28px) !important; max-width: calc(100vw - 28px) !important; border-radius: 14px; }

  /* 筛选栏与表单项：全宽触控友好 */
  .filter-bar { gap: 8px !important; margin-bottom: 10px !important; }
  .filter-bar .el-input, .filter-bar .el-select, .filter-bar .el-date-editor { width: 100% !important; max-width: 100% !important; }
  .filter-bar .el-button { flex: 1 1 auto; }
  .el-form-item { margin-bottom: 14px; }
  .el-input, .el-select { font-size: 14px; }

  /* 表格与卡片 */
  .el-table { font-size: 12.5px; }
  .el-table .cell { padding: 0 8px; }
  .table-card { padding: 8px !important; border-radius: 12px !important; }
  .el-card__body { padding: 13px !important; }
  .el-card__header { padding: 12px 14px !important; }
  .el-pagination { flex-wrap: wrap; row-gap: 6px; justify-content: center; }

  /* 统计卡片行：2 列布局 */
  .stat-row > .el-col { flex: 0 0 50% !important; max-width: 50% !important; padding-left: 5px !important; padding-right: 5px !important; margin-bottom: 8px; }
  .stat-row { margin-left: -5px !important; margin-right: -5px !important; }

  /* 仪表盘：图表卡片单列堆叠 */
  .dashboard .el-row { margin-left: 0 !important; margin-right: 0 !important; }
  .dashboard .el-row > .el-col { padding-left: 0 !important; padding-right: 0 !important; margin-bottom: 10px; }
  .dashboard .el-row:not(.stat-row) > .el-col { flex: 0 0 100% !important; max-width: 100% !important; }
  .dashboard .stat-card { padding: 12px !important; }
  .dashboard .stat-value { font-size: 20px !important; }

  /* 待办任务 */
  .task-overview { max-width: 100% !important; }
  .task-overview .card-row > .el-col { margin-bottom: 10px; }
  .task-overview .section-head { flex-wrap: wrap; gap: 6px; }
  .task-overview .stat-grid .el-col { flex: 0 0 50% !important; max-width: 50% !important; padding-left: 4px !important; padding-right: 4px !important; }
  .task-overview .stat-grid { margin-left: -4px !important; margin-right: -4px !important; }
  .task-overview .mini-stat { padding: 12px 8px !important; }
  .task-overview .mini-value { font-size: 20px !important; }
  .task-overview .todo-card { flex-wrap: wrap; padding: 14px !important; gap: 10px; }
  .task-overview .todo-action { width: 100%; justify-content: flex-end; }

  /* 信息资产总览（左右分栏 → 上下布局） */
  .asset-page { height: auto !important; min-height: calc(100dvh - 80px) !important; padding: 10px !important; }
  .asset-content { flex-direction: column !important; overflow: visible !important; gap: 10px !important; }
  .tree-panel { width: 100% !important; flex: none !important; max-height: 240px !important; }
  .tree-resizer { display: none !important; }
  .detail-panel { padding: 10px !important; overflow: visible !important; }
  .vm-split { flex-direction: column !important; overflow: visible !important; min-height: 0 !important; }
  .vm-folder-tree { width: 100% !important; flex: none !important; max-height: 190px !important; }
  .vm-table-wrap { overflow: visible !important; }
  .asset-page .el-table { max-height: none !important; }

  /* 资产画像 / 监控等左右布局页面 */
  .split-panel, .two-col, .side-layout { flex-direction: column !important; }
}
</style>
