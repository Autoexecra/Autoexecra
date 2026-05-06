let dashboardOverview = null;

function buildMetricCards(overview) {
  const configuredSkills = overview.config?.skills?.entries || {};
  const enabledSkills = Object.values(configuredSkills).filter((item) => item && item.enabled).length;
  const totalSkills = Object.keys(configuredSkills).length;
  const enabledTargets = (overview.targets || []).filter((item) => item.enabled).length;
  const readyModels = (overview.models || []).filter((item) => item.has_credentials).length;
  const manual = overview.manual_results || {};
  const unmatched = (manual.total || 0) - (manual.matched || 0);
  const cards = [
    {label: '可用模型', value: String(readyModels), meta: `总计 ${(overview.models || []).length} 个 provider`},
    {label: '启用 Skills', value: String(enabledSkills), meta: `总计 ${totalSkills} 个 skill`},
    {label: '启用 Targets', value: String(enabledTargets), meta: `总计 ${(overview.targets || []).length} 个 target`},
    {label: '手工回归', value: manual.exists ? `${manual.matched}/${manual.total}` : '未生成', meta: unmatched > 0 ? `未匹配 ${unmatched} 项` : '50 项逐条执行摘要'},
  ];
  return cards.map((item) => `
    <article class="metric-card">
      <div class="metric-label">${escapeHtml(item.label)}</div>
      <div class="metric-value">${escapeHtml(item.value)}</div>
      <div class="metric-meta">${escapeHtml(item.meta)}</div>
    </article>`).join('');
}

function renderRecentRuns(items) {
  const box = document.getElementById('recentRuns');
  if (!items.length) {
    box.innerHTML = '<div class="helper">暂无运行元数据。</div>';
    return;
  }
  box.innerHTML = items.slice(0, 6).map((item) => `
    <article class="mini-card">
      <h3>${escapeHtml(item.plan_name || item.run_id || 'unknown')}</h3>
      <div class="chip-row">
        <span class="chip">${item.passed ? 'PASS' : 'FAIL'}</span>
        <span class="chip">${escapeHtml(item.task || '无任务说明')}</span>
      </div>
      <p>${escapeHtml(shortText(item.route_reason || '暂无路由说明。', 92))}</p>
      <div>${renderPills(item.skills || [])}</div>
      <p>报告: ${renderPath(item.report_file)}</p>
    </article>
  `).join('');
}

function renderReadiness(overview) {
  const box = document.getElementById('readinessGrid');
  const configuredSkills = overview.config?.skills?.entries || {};
  const enabledSkills = Object.entries(configuredSkills).filter(([, item]) => item && item.enabled).map(([name]) => name);
  const enabledTargets = (overview.targets || []).filter((item) => item.enabled);
  const readyModels = (overview.models || []).filter((item) => item.has_credentials);
  const suite = overview.default_suite || {};
  const examples = overview.examples || [];

  const cards = [
    {
      title: '默认回归套件',
      body: `${suite.name || 'embedded_regression_suite_50'} 已挂载，默认可执行 ${suite.cases?.length || 0} 个 case。`,
      meta: [suite.path || '未配置', `${suite.cases?.length || 0} cases`],
    },
    {
      title: '技能状态',
      body: enabledSkills.length ? `当前启用 ${enabledSkills.length} 个 skills，优先展示前 4 个。` : '当前没有启用的 skills。',
      meta: enabledSkills.slice(0, 4),
    },
    {
      title: '目标状态',
      body: enabledTargets.length ? `当前可用目标 ${enabledTargets.length} 个。` : '当前没有启用目标。',
      meta: enabledTargets.slice(0, 3).map((item) => `${item.name} (${item.type})`),
    },
    {
      title: '执行样例',
      body: `内置样例 ${examples.length} 个，常用用于快速填充执行中心。`,
      meta: examples.slice(0, 3).map((item) => item.path),
    },
    {
      title: '模型就绪度',
      body: readyModels.length ? '以下模型当前具备凭证或自动发现能力。' : '当前没有检测到可立即使用的模型。',
      meta: readyModels.slice(0, 4).map((item) => item.key || item.model || 'unknown'),
    },
  ];

  box.innerHTML = cards.map((item) => `
    <article class="mini-card">
      <h4>${escapeHtml(item.title)}</h4>
      <p>${escapeHtml(item.body)}</p>
      <div>${renderPills(item.meta || [])}</div>
    </article>
  `).join('');
}

function renderManualSummary(manual) {
  const box = document.getElementById('manualSummary');
  if (!manual || !manual.exists) {
    box.innerHTML = '<div class="helper">尚未生成手工回归摘要。</div>';
    return;
  }
  const rows = (manual.items || []).slice(0, 8).map((item) => `
    <tr>
      <td>${escapeHtml(item.case_id)}</td>
      <td>${escapeHtml(String(item.actual_success))}</td>
      <td>${escapeHtml(String(item.matched_expectation))}</td>
      <td>${escapeHtml(item.report_file || '')}</td>
    </tr>
  `).join('');
  box.innerHTML = `
    <table>
      <thead>
        <tr><th>Case</th><th>Actual</th><th>Matched</th><th>Report</th></tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>`;
}

async function refreshDashboard() {
  try {
    const overview = await fetchJson('/api/overview');
    dashboardOverview = overview;
    document.getElementById('overviewCards').innerHTML = buildMetricCards(overview);
    renderRecentRuns(overview.recent_runs || []);
    renderReadiness(overview);
    renderManualSummary(overview.manual_results || {});
    setStatus('overviewStatus', `工作台已刷新，默认套件 ${overview.default_suite?.cases?.length || 0} 个 case。`, 'ok');
  } catch (error) {
    setStatus('overviewStatus', error.message || String(error), 'err');
  }
}

window.refreshDashboard = refreshDashboard;
window.addEventListener('DOMContentLoaded', refreshDashboard);