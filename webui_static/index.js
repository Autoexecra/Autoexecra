let overviewCache = null;

function buildMetricCards(overview) {
  const configuredSkills = overview.config?.skills?.entries || {};
  const enabledSkills = Object.values(configuredSkills).filter((item) => item && item.enabled).length;
  const totalSkills = Object.keys(configuredSkills).length;
  const enabledTargets = (overview.targets || []).filter((item) => item.enabled).length;
  const readyModels = (overview.models || []).filter((item) => item.has_credentials).length;
  const manual = overview.manual_results || {};
  const cards = [
    {label: '可用模型', value: String(readyModels), meta: `总计 ${(overview.models || []).length}`},
    {label: '启用 Skills', value: String(enabledSkills), meta: `总计 ${totalSkills}`},
    {label: '启用 Targets', value: String(enabledTargets), meta: `总计 ${(overview.targets || []).length}`},
    {label: '手工回归', value: manual.exists ? `${manual.matched}/${manual.total}` : '未生成', meta: '50 项逐条执行摘要'},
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
  box.innerHTML = items.map((item) => `
    <article class="mini-card">
      <h3>${escapeHtml(item.plan_name || item.run_id || 'unknown')}</h3>
      <div class="chip-row">
        <span class="chip">${item.passed ? 'PASS' : 'FAIL'}</span>
        <span class="chip">${escapeHtml(item.task || '无任务说明')}</span>
      </div>
      <p>${escapeHtml(item.route_reason || '')}</p>
      <div>${renderPills(item.skills || [])}</div>
      <p>报告: ${renderPath(item.report_file)}</p>
    </article>
  `).join('');
}

function renderSkillsAndTargets(overview) {
  const skillsBox = document.getElementById('skillsSummary');
  const targetsBox = document.getElementById('targetsSummary');
  const configuredSkills = overview.config?.skills?.entries || {};
  const skillDetails = new Map((overview.skills || []).map((item) => [item.name, item]));
  skillsBox.innerHTML = Object.entries(configuredSkills).slice(0, 10).map(([name, config]) => {
    const item = skillDetails.get(name) || {};
    return `
    <article class="mini-card">
      <h4>${escapeHtml(name)}</h4>
      <div class="chip-row">
        <span class="chip">${config.enabled ? 'enabled' : 'disabled'}</span>
        <span class="chip">${escapeHtml(item.format || 'unknown')}</span>
        <span class="chip">template ${item.has_test_steps_template ? 'yes' : 'no'}</span>
      </div>
      <p>${escapeHtml(item.description || '')}</p>
    </article>
  `;
  }).join('');
  targetsBox.innerHTML = (overview.targets || []).map((item) => `
    <article class="mini-card">
      <h4>${escapeHtml(item.name)}</h4>
      <div class="chip-row">
        <span class="chip">${escapeHtml(item.type)}</span>
        <span class="chip">${item.enabled ? 'enabled' : 'disabled'}</span>
      </div>
      <p>host: ${escapeHtml(item.host || 'local')} / workspace: ${escapeHtml(item.workspace || '')}</p>
    </article>
  `).join('');
}

function renderExamples(overview) {
  const box = document.getElementById('examplesSummary');
  box.innerHTML = (overview.examples || []).slice(0, 8).map((item) => `
    <article class="mini-card">
      <h4>${escapeHtml(item.name)}</h4>
      <p>${escapeHtml(item.path)}</p>
      <div class="chip-row">
        <span class="chip">steps ${escapeHtml(item.step_count || 0)}</span>
        <span class="chip">score ${escapeHtml(item.complexity_score || 0)}</span>
        <span class="chip">${escapeHtml(item.target_profile || 'local')}</span>
      </div>
    </article>
  `).join('');
}

function renderManualSummary(manual) {
  const box = document.getElementById('manualSummary');
  if (!manual || !manual.exists) {
    box.innerHTML = '<div class="helper">尚未生成手工回归摘要。</div>';
    return;
  }
  const rows = (manual.items || []).slice(0, 12).map((item) => `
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

function renderCases(overview) {
  const box = document.getElementById('caseLauncher');
  const status = document.getElementById('caseLauncherStatus');
  if (!box || !status) {
    return;
  }
  const allCases = overview.default_suite?.cases || [];
  const manualMap = new Map((overview.manual_results?.items || []).map((item) => [item.case_id, item]));
  const needle = (document.getElementById('caseSearch')?.value || '').trim().toLowerCase();
  const filtered = allCases.filter((item) => {
    const haystack = [item.id, item.task, item.description, item.test_steps, ...(item.skills || [])].join(' ').toLowerCase();
    return !needle || haystack.includes(needle);
  });
  if (!filtered.length) {
    box.innerHTML = '<div class="helper">没有匹配的 case。</div>';
    setStatus('caseLauncherStatus', `当前筛选无结果，原始总数 ${allCases.length}。`, 'warn');
    return;
  }
  box.innerHTML = filtered.map((item) => {
    const manual = manualMap.get(item.id);
    const resultClass = !manual ? '' : (manual.matched_expectation ? 'pass' : 'fail');
    const resultText = !manual ? '未记录手工结果' : (manual.matched_expectation ? '手工验证通过' : '手工结果未匹配');
    return `
      <article class="case-card">
        <div class="chip-row">
          <span class="chip">${escapeHtml(item.id)}</span>
          <span class="chip">${item.expected_success ? 'expected PASS' : 'expected FAIL'}</span>
        </div>
        <h4>${escapeHtml(item.task || item.id)}</h4>
        <p>${escapeHtml(item.description || '')}</p>
        <p>steps: ${escapeHtml(item.test_steps || '')}</p>
        <div>${renderPills(item.skills || [])}</div>
        <div class="case-footer">
          <span class="helper case-result ${resultClass}">${escapeHtml(resultText)}</span>
          <button class="btn btn-primary" type="button" onclick="runCaseById('${escapeHtml(item.id)}')">执行这个 case</button>
        </div>
      </article>
    `;
  }).join('');
  setStatus('caseLauncherStatus', `已加载 ${filtered.length} / ${allCases.length} 个 case。`, 'ok');
}

async function refreshOverview() {
  try {
    const overview = await fetchJson('/api/overview');
    overviewCache = overview;
    document.getElementById('overviewCards').innerHTML = buildMetricCards(overview);
    renderRecentRuns(overview.recent_runs || []);
    renderSkillsAndTargets(overview);
    renderExamples(overview);
    renderManualSummary(overview.manual_results || {});
    renderCases(overview);
    if (overview.default_suite?.path) {
      document.getElementById('suitePath').value = overview.default_suite.path;
    }
    setStatus('overviewStatus', '总览已刷新。', 'ok');
  } catch (error) {
    setStatus('overviewStatus', error.message || String(error), 'err');
  }
}

async function validatePlan() {
  try {
    const result = await postAction('validate-steps', {test_steps: document.getElementById('testStepsPath').value.trim()});
    document.getElementById('actionOutput').textContent = prettyJson(result);
    setStatus('actionStatus', `校验通过: ${result.name} / ${result.step_count} steps`, 'ok');
  } catch (error) {
    setStatus('actionStatus', error.message || String(error), 'err');
  }
}

async function runPlan() {
  try {
    const result = await postAction('', {
      test_steps: document.getElementById('testStepsPath').value.trim(),
      task: document.getElementById('taskText').value.trim(),
      skills: document.getElementById('skillsText').value.trim(),
    });
    document.getElementById('actionOutput').textContent = prettyJson(result);
    setStatus('actionStatus', `单 plan 执行完成: ${result.success}`, result.success ? 'ok' : 'warn');
    await refreshOverview();
  } catch (error) {
    setStatus('actionStatus', error.message || String(error), 'err');
  }
}

async function runSuite() {
  try {
    const result = await postAction('run-suite', {suite: document.getElementById('suitePath').value.trim()});
    document.getElementById('actionOutput').textContent = prettyJson(result);
    setStatus('actionStatus', `suite 执行完成: ${result.passed}`, result.passed ? 'ok' : 'warn');
    await refreshOverview();
  } catch (error) {
    setStatus('actionStatus', error.message || String(error), 'err');
  }
}

async function runCase() {
  try {
    const result = await postAction('run-case', {
      suite: document.getElementById('suitePath').value.trim(),
      case: document.getElementById('caseId').value.trim(),
    });
    document.getElementById('actionOutput').textContent = prettyJson(result);
    setStatus('actionStatus', `case 执行完成: ${result.matched_expectation}`, result.matched_expectation ? 'ok' : 'warn');
    await refreshOverview();
  } catch (error) {
    setStatus('actionStatus', error.message || String(error), 'err');
  }
}

function runCaseById(caseId) {
  document.getElementById('caseId').value = caseId;
  window.scrollTo({top: 0, behavior: 'smooth'});
  runCase();
}

function clearCaseSearch() {
  const input = document.getElementById('caseSearch');
  if (!input) {
    return;
  }
  input.value = '';
  if (overviewCache) {
    renderCases(overviewCache);
  }
}

async function generatePlan() {
  try {
    const result = await postAction('generate-test-steps', {
      skills: document.getElementById('skillsText').value.trim(),
      task: document.getElementById('taskText').value.trim(),
      output: document.getElementById('genOutput').value.trim(),
      target: document.getElementById('genTarget').value.trim(),
      target_profile: document.getElementById('genTargetProfile').value.trim(),
    });
    document.getElementById('actionOutput').textContent = prettyJson(result);
    setStatus('actionStatus', `已生成 teststeps: ${result.path}`, 'ok');
    document.getElementById('testStepsPath').value = result.path.replace(window.location.origin, '');
  } catch (error) {
    setStatus('actionStatus', error.message || String(error), 'err');
  }
}

window.addEventListener('DOMContentLoaded', refreshOverview);
window.addEventListener('DOMContentLoaded', () => {
  const input = document.getElementById('caseSearch');
  if (input) {
    input.addEventListener('input', () => {
      if (overviewCache) {
        renderCases(overviewCache);
      }
    });
  }
});