let casesOverview = null;
let lastCaseTerminalEntries = [];

function buildCaseStats(overview) {
  const allCases = overview.default_suite?.cases || [];
  const manual = overview.manual_results || {};
  const expectedPass = allCases.filter((item) => item.expected_success).length;
  const expectedFail = allCases.length - expectedPass;
  const cards = [
    {label: '回归 Case', value: String(allCases.length), meta: overview.default_suite?.path || '默认 suite'},
    {label: 'expected PASS', value: String(expectedPass), meta: '正常路径'},
    {label: 'expected FAIL', value: String(expectedFail), meta: '失败链路验证'},
    {label: '手工匹配', value: manual.exists ? `${manual.matched}/${manual.total}` : '未生成', meta: manual.failed ? `未匹配 ${manual.failed} 项` : '人工回归对照'},
  ];
  return cards.map((item) => `
    <article class="metric-card">
      <div class="metric-label">${escapeHtml(item.label)}</div>
      <div class="metric-value">${escapeHtml(item.value)}</div>
      <div class="metric-meta">${escapeHtml(item.meta)}</div>
    </article>`).join('');
}

function filterCases(allCases, manualMap) {
  const needle = (document.getElementById('caseSearch')?.value || '').trim().toLowerCase();
  const expected = document.getElementById('caseExpectationFilter')?.value || 'all';
  const resultFilter = document.getElementById('caseResultFilter')?.value || 'all';
  return allCases.filter((item) => {
    const manual = manualMap.get(item.id);
    const haystack = [item.id, item.task, item.description, item.test_steps, ...(item.skills || [])].join(' ').toLowerCase();
    if (needle && !haystack.includes(needle)) {
      return false;
    }
    if (expected === 'pass' && !item.expected_success) {
      return false;
    }
    if (expected === 'fail' && item.expected_success) {
      return false;
    }
    if (resultFilter === 'matched' && !(manual && manual.matched_expectation)) {
      return false;
    }
    if (resultFilter === 'unmatched' && !(manual && !manual.matched_expectation)) {
      return false;
    }
    if (resultFilter === 'missing' && manual) {
      return false;
    }
    return true;
  });
}

function renderCases() {
  const box = document.getElementById('caseLauncher');
  if (!box || !casesOverview) {
    return;
  }
  const allCases = casesOverview.default_suite?.cases || [];
  const manualMap = new Map((casesOverview.manual_results?.items || []).map((item) => [item.case_id, item]));
  const filtered = filterCases(allCases, manualMap);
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
        <p>${escapeHtml(item.description || '无额外描述')}</p>
        <p>steps: ${escapeHtml(item.test_steps || '')}</p>
        <div>${renderPills(item.skills || [])}</div>
        <div class="case-footer">
          <span class="helper case-result ${resultClass}">${escapeHtml(resultText)}</span>
          <div class="case-card-actions">
            <button class="btn btn-secondary" type="button" onclick="prefillCaseForm('${escapeHtml(item.id)}')">填入编辑器</button>
            <button class="btn btn-primary" type="button" onclick="runCaseById('${escapeHtml(item.id)}')">执行这个 case</button>
          </div>
        </div>
      </article>
    `;
  }).join('');
  setStatus('caseLauncherStatus', `已加载 ${filtered.length} / ${allCases.length} 个 case。`, 'ok');
}

function findCaseById(caseId) {
  const allCases = casesOverview?.default_suite?.cases || [];
  return allCases.find((item) => item.id === caseId) || null;
}

function resetCaseForm() {
  ['newCaseId', 'newCaseTestSteps', 'newCaseTask', 'newCaseSkills', 'newCaseDescription'].forEach((id) => {
    const element = document.getElementById(id);
    if (element) {
      element.value = '';
    }
  });
  document.getElementById('newCaseExpectedSuccess').checked = true;
  document.getElementById('newCaseOverwrite').checked = false;
}

function prefillCaseForm(caseId) {
  const item = findCaseById(caseId);
  if (!item) {
    setStatus('caseActionStatus', `未找到 case: ${caseId}`, 'err');
    return;
  }
  document.getElementById('newCaseId').value = item.id;
  document.getElementById('newCaseTestSteps').value = item.test_steps || '';
  document.getElementById('newCaseTask').value = item.task || '';
  document.getElementById('newCaseSkills').value = (item.skills || []).join(',');
  document.getElementById('newCaseDescription').value = item.description || '';
  document.getElementById('newCaseExpectedSuccess').checked = Boolean(item.expected_success);
  document.getElementById('newCaseOverwrite').checked = true;
  setStatus('caseActionStatus', `已将 ${caseId} 填入右侧编辑器。`, 'ok');
}

function renderCaseTerminal(result) {
  const steps = extractStepResults(result);
  lastCaseTerminalEntries = buildTerminalEntriesFromSteps(steps, `case ${result?.case?.id || ''}`);
  const host = document.getElementById('caseTerminalLog');
  if (!host) {
    return;
  }
  host.innerHTML = renderTerminalEntries(lastCaseTerminalEntries, '执行 case 后，这里会显示命令明细。');
}

async function runCaseById(caseId) {
  try {
    const result = await postAction('run-case', {
      suite: document.getElementById('caseSuitePath').value.trim(),
      case: caseId,
    });
    document.getElementById('caseActionOutput').textContent = prettyJson(result);
    renderCaseTerminal(result);
    const success = Boolean(result.result?.success);
    setStatus('caseActionStatus', `case ${caseId} 执行完成，matched_expectation=${result.matched_expectation}`, success ? 'ok' : 'warn');
    await loadCasesPage({preserveActionStatus: true});
  } catch (error) {
    setStatus('caseActionStatus', error.message || String(error), 'err');
  }
}

async function saveCase() {
  try {
    const payload = {
      suite: document.getElementById('caseSuitePath').value.trim(),
      id: document.getElementById('newCaseId').value.trim(),
      test_steps: document.getElementById('newCaseTestSteps').value.trim(),
      task: document.getElementById('newCaseTask').value.trim(),
      skills: splitCsv(document.getElementById('newCaseSkills').value),
      expected_success: document.getElementById('newCaseExpectedSuccess').checked,
      description: document.getElementById('newCaseDescription').value.trim(),
      overwrite: document.getElementById('newCaseOverwrite').checked,
    };
    const result = await postAction('add-case', payload);
    document.getElementById('caseActionOutput').textContent = prettyJson(result);
    const statusKind = result.test_steps_exists ? 'ok' : 'warn';
    const message = result.test_steps_exists
      ? `case ${result.case?.id} 已${result.action === 'updated' ? '更新' : '新增'}到 suite。`
      : `case ${result.case?.id} 已保存，但 teststeps 文件当前不存在。`;
    setStatus('caseActionStatus', message, statusKind);
    await loadCasesPage({preserveActionStatus: true});
  } catch (error) {
    setStatus('caseActionStatus', error.message || String(error), 'err');
  }
}

function clearCaseFilters() {
  document.getElementById('caseSearch').value = '';
  document.getElementById('caseExpectationFilter').value = 'all';
  document.getElementById('caseResultFilter').value = 'all';
  renderCases();
}

async function loadCasesPage(options = {}) {
  try {
    const preserveActionStatus = Boolean(options.preserveActionStatus);
    casesOverview = await fetchJson('/api/overview');
    document.getElementById('caseStats').innerHTML = buildCaseStats(casesOverview);
    if (casesOverview.default_suite?.path) {
      document.getElementById('caseSuitePath').value = casesOverview.default_suite.path;
    }
    renderCases();
    const host = document.getElementById('caseTerminalLog');
    if (host) {
      host.innerHTML = renderTerminalEntries(lastCaseTerminalEntries, '执行 case 后，这里会显示命令明细。');
    }
    if (!preserveActionStatus) {
      setStatus('caseActionStatus', 'Case 库已加载，可以直接搜索或执行。', 'ok');
    }
  } catch (error) {
    setStatus('caseLauncherStatus', error.message || String(error), 'err');
  }
}

window.runCaseById = runCaseById;
window.prefillCaseForm = prefillCaseForm;
window.resetCaseForm = resetCaseForm;
window.saveCase = saveCase;
window.clearCaseFilters = clearCaseFilters;
window.loadCasesPage = loadCasesPage;

window.addEventListener('DOMContentLoaded', loadCasesPage);
window.addEventListener('DOMContentLoaded', () => {
  ['caseSearch', 'caseExpectationFilter', 'caseResultFilter'].forEach((id) => {
    const element = document.getElementById(id);
    if (element) {
      element.addEventListener('input', renderCases);
      element.addEventListener('change', renderCases);
    }
  });
});