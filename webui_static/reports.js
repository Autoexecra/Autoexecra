let reportsOverview = null;
let reportItems = [];
let activeReportPath = '';
const MANUAL_SKILL_CASES_KEY = 'embedded-agent-manual-skill-cases';
let manualSkillCaseIds = loadStoredJson(MANUAL_SKILL_CASES_KEY, []);

function reportKindLabel(kind) {
  if (kind === 'suite') {
    return 'suite 报告';
  }
  if (kind === 'manual-summary') {
    return '手工回归摘要';
  }
  return '单次运行报告';
}

function buildReportCards(overview, items) {
  const recentRuns = overview.recent_runs || [];
  const manual = overview.manual_results || {};
  const cards = [
    {label: '报告文件', value: String(items.length), meta: items[0] ? `最新更新时间 ${formatDateTime(items[0].updated_at)}` : '暂无报告'},
    {label: 'suite 报告', value: String(items.filter((item) => item.kind === 'suite').length), meta: '回归套件执行记录'},
    {label: '最近成功', value: String(recentRuns.filter((item) => item.passed).length), meta: `最近运行 ${recentRuns.length} 条`},
    {label: '手工回归', value: manual.exists ? `${manual.matched}/${manual.total}` : '未生成', meta: manual.failed ? `未匹配 ${manual.failed} 项` : '手工总结已就绪'},
  ];
  return cards.map((item) => `
    <article class="metric-card">
      <div class="metric-label">${escapeHtml(item.label)}</div>
      <div class="metric-value">${escapeHtml(item.value)}</div>
      <div class="metric-meta">${escapeHtml(item.meta)}</div>
    </article>`).join('');
}

function filteredReports() {
  const needle = (document.getElementById('reportSearch')?.value || '').trim().toLowerCase();
  const kind = document.getElementById('reportKindFilter')?.value || 'all';
  return reportItems.filter((item) => {
    const haystack = [item.name, item.task, item.plan_name, item.route_reason, item.path].join(' ').toLowerCase();
    if (needle && !haystack.includes(needle)) {
      return false;
    }
    if (kind !== 'all' && item.kind !== kind) {
      return false;
    }
    return true;
  });
}

function renderReportList() {
  const box = document.getElementById('reportList');
  const filtered = filteredReports();
  if (!filtered.length) {
    box.innerHTML = '<div class="helper">没有匹配的报告。</div>';
    setStatus('reportListStatus', `当前筛选无结果，原始总数 ${reportItems.length}。`, 'warn');
    return;
  }
  box.innerHTML = filtered.map((item) => `
    <button class="report-item ${item.path === activeReportPath ? 'active' : ''}" type="button" onclick="openReport('${escapeHtml(item.path)}')">
      <h4>${escapeHtml(item.task || item.plan_name || item.name)}</h4>
      <div class="chip-row">
        <span class="chip">${escapeHtml(reportKindLabel(item.kind))}</span>
        <span class="chip">${escapeHtml(formatDateTime(item.updated_at))}</span>
        ${typeof item.passed === 'boolean' ? `<span class="chip">${item.passed ? 'PASS' : 'FAIL'}</span>` : ''}
      </div>
      <p>${escapeHtml(shortText(item.route_reason || item.path, 120))}</p>
      <small>${escapeHtml(item.path)}</small>
    </button>
  `).join('');
  setStatus('reportListStatus', `已加载 ${filtered.length} / ${reportItems.length} 份报告。`, 'ok');
}

function renderReportViewer(result) {
  const item = reportItems.find((entry) => entry.path === result.path) || {};
  document.getElementById('reportViewerTitle').textContent = item.task || item.plan_name || result.name || '报告内容';
  const metadata = result.metadata || {};
  const chips = [
    reportKindLabel(result.kind),
    result.path,
    item.updated_at ? formatDateTime(item.updated_at) : '',
  ];
  if (typeof metadata.passed === 'boolean') {
    chips.push(metadata.passed ? 'PASS' : 'FAIL');
  }
  if (metadata.task) {
    chips.push(metadata.task);
  }
  document.getElementById('reportViewerMeta').innerHTML = renderPills(chips.filter(Boolean));
  document.getElementById('reportViewer').textContent = result.content || '报告内容为空。';
}

function saveManualSkillSelection() {
  saveStoredJson(MANUAL_SKILL_CASES_KEY, manualSkillCaseIds);
}

function syncManualSkillCasesField() {
  const element = document.getElementById('manualSkillCases');
  if (element) {
    element.value = manualSkillCaseIds.join(',');
  }
}

function readManualSkillCasesField() {
  manualSkillCaseIds = splitCsv(document.getElementById('manualSkillCases')?.value || '');
  saveManualSkillSelection();
  renderManualCasePicker();
}

function toggleManualCase(caseId) {
  if (manualSkillCaseIds.includes(caseId)) {
    manualSkillCaseIds = manualSkillCaseIds.filter((item) => item !== caseId);
  } else {
    manualSkillCaseIds = [...manualSkillCaseIds, caseId];
  }
  saveManualSkillSelection();
  syncManualSkillCasesField();
  renderManualCasePicker();
}

function setManualCaseIds(caseIds) {
  manualSkillCaseIds = Array.from(new Set(caseIds.filter(Boolean)));
  saveManualSkillSelection();
  syncManualSkillCasesField();
  renderManualCasePicker();
}

function useAllManualCases() {
  const items = reportsOverview?.manual_results?.items || [];
  setManualCaseIds(items.map((item) => item.case_id));
  setStatus('manualSkillStatus', `已选中全部 ${manualSkillCaseIds.length} 个手工 case。`, 'ok');
}

function useUnmatchedManualCases() {
  const items = reportsOverview?.manual_results?.items || [];
  setManualCaseIds(items.filter((item) => !item.matched_expectation).map((item) => item.case_id));
  setStatus('manualSkillStatus', `已选中 ${manualSkillCaseIds.length} 个未匹配 case。`, manualSkillCaseIds.length ? 'warn' : 'ok');
}

function renderManualCasePicker() {
  const host = document.getElementById('manualCasePicker');
  if (!host) {
    return;
  }
  const items = reportsOverview?.manual_results?.items || [];
  if (!items.length) {
    host.innerHTML = '<div class="helper">当前没有可用的手工回归条目。</div>';
    return;
  }
  host.innerHTML = items.map((item) => {
    const active = manualSkillCaseIds.includes(item.case_id);
    const statusClass = item.matched_expectation ? 'ok' : 'warn';
    return `
      <button class="selection-chip ${active ? 'active' : ''} ${statusClass}" type="button" onclick="toggleManualCase('${escapeHtml(item.case_id)}')">
        <span>${escapeHtml(item.case_id)}</span>
        <small>${item.matched_expectation ? '匹配' : '未匹配'}</small>
      </button>
    `;
  }).join('');
}

async function summarizeManualSkill() {
  try {
    readManualSkillCasesField();
    const result = await postAction('summarize-manual-skill', {
      name: document.getElementById('manualSkillName').value.trim(),
      description: document.getElementById('manualSkillDescription').value.trim(),
      case_ids: manualSkillCaseIds,
    });
    document.getElementById('manualSkillOutput').textContent = prettyJson(result);
    setStatus('manualSkillStatus', `已生成 skill ${result.skill_id}，共汇总 ${result.case_count} 个 case。`, 'ok');
  } catch (error) {
    setStatus('manualSkillStatus', error.message || String(error), 'err');
  }
}

function preferredReportPath() {
  const manualSummary = reportItems.find((item) => item.kind === 'manual-summary');
  return activeReportPath || manualSummary?.path || reportItems[0]?.path || '';
}

async function openReport(path) {
  try {
    const result = await postAction('read-report', {path});
    activeReportPath = result.path;
    renderReportViewer(result);
    renderReportList();
  } catch (error) {
    setStatus('reportListStatus', error.message || String(error), 'err');
  }
}

function clearReportFilters() {
  document.getElementById('reportSearch').value = '';
  document.getElementById('reportKindFilter').value = 'all';
  renderReportList();
}

async function refreshReportsPage() {
  try {
    reportsOverview = await fetchJson('/api/overview');
    const bundle = await postAction('list-reports');
    reportItems = bundle.reports || [];
    document.getElementById('reportCards').innerHTML = buildReportCards(reportsOverview, reportItems);
    syncManualSkillCasesField();
    renderManualCasePicker();
    renderReportList();
    const path = preferredReportPath();
    if (path) {
      await openReport(path);
    } else {
      document.getElementById('reportViewer').textContent = '当前没有可展示的报告。';
    }
  } catch (error) {
    setStatus('reportListStatus', error.message || String(error), 'err');
  }
}

window.openReport = openReport;
window.clearReportFilters = clearReportFilters;
window.refreshReportsPage = refreshReportsPage;
window.toggleManualCase = toggleManualCase;
window.useAllManualCases = useAllManualCases;
window.useUnmatchedManualCases = useUnmatchedManualCases;
window.summarizeManualSkill = summarizeManualSkill;

window.addEventListener('DOMContentLoaded', refreshReportsPage);
window.addEventListener('DOMContentLoaded', () => {
  ['reportSearch', 'reportKindFilter'].forEach((id) => {
    const element = document.getElementById(id);
    if (element) {
      element.addEventListener('input', renderReportList);
      element.addEventListener('change', renderReportList);
    }
  });
  const manualCasesField = document.getElementById('manualSkillCases');
  if (manualCasesField) {
    manualCasesField.addEventListener('change', readManualSkillCasesField);
  }
});