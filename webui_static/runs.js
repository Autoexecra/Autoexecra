let runsOverview = null;
const RUNS_TERMINAL_HISTORY_KEY = 'embedded-agent-runs-terminal-history';
let terminalHistory = loadStoredJson(RUNS_TERMINAL_HISTORY_KEY, []);

function buildRunOverviewCards(overview) {
  const readyModels = (overview.models || []).filter((item) => item.has_credentials).length;
  const recentRuns = overview.recent_runs || [];
  const manual = overview.manual_results || {};
  const cards = [
    {label: '默认 suite', value: String(overview.default_suite?.cases?.length || 0), meta: overview.default_suite?.path || '未配置'},
    {label: '内置样例', value: String((overview.examples || []).length), meta: '可快速回填执行表单'},
    {label: '最近执行', value: String(recentRuns.length), meta: recentRuns[0]?.task || '暂无最近执行'},
    {label: '就绪模型', value: String(readyModels), meta: manual.exists ? `手工回归 ${manual.matched}/${manual.total}` : '等待回归摘要'},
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
    box.innerHTML = '<div class="helper">暂无最近执行记录。</div>';
    return;
  }
  box.innerHTML = items.slice(0, 6).map((item) => `
    <article class="mini-card">
      <h4>${escapeHtml(item.plan_name || item.run_id || 'unknown')}</h4>
      <div class="chip-row">
        <span class="chip">${item.passed ? 'PASS' : 'FAIL'}</span>
        <span class="chip">${escapeHtml(item.task || '无任务说明')}</span>
      </div>
      <p>${escapeHtml(shortText(item.route_reason || '暂无路由说明。', 96))}</p>
      <div>${renderPills(item.skills || [])}</div>
    </article>
  `).join('');
}

function saveTerminalHistory() {
  saveStoredJson(RUNS_TERMINAL_HISTORY_KEY, terminalHistory);
}

function renderTerminalHistory() {
  const box = document.getElementById('terminalOutput');
  if (!box) {
    return;
  }
  box.innerHTML = renderTerminalEntries(terminalHistory, '终端回放为空。你可以先执行一条命令，或者跑一个 case 看步骤命令。');
}

function prependTerminalEntries(entries) {
  if (!entries.length) {
    return;
  }
  terminalHistory = [...entries, ...terminalHistory].slice(0, 32);
  saveTerminalHistory();
  renderTerminalHistory();
}

function rememberRunCommands(payload, source) {
  const entries = buildTerminalEntriesFromSteps(extractStepResults(payload), source);
  prependTerminalEntries(entries);
}

function useExample(path, name) {
  document.getElementById('testStepsPath').value = path;
  document.getElementById('taskText').value = name || '板卡功能测试';
  setStatus('actionStatus', `已填入样例 ${path}。`, 'ok');
}

function renderExamples(items) {
  const box = document.getElementById('exampleQuickFill');
  if (!items.length) {
    box.innerHTML = '<div class="helper">暂无样例。</div>';
    return;
  }
  box.innerHTML = items.slice(0, 8).map((item) => `
    <article class="mini-card">
      <h4>${escapeHtml(item.name)}</h4>
      <p>${escapeHtml(item.path)}</p>
      <div class="chip-row">
        <span class="chip">steps ${escapeHtml(item.step_count || 0)}</span>
        <span class="chip">${escapeHtml(item.target_profile || 'local')}</span>
      </div>
      <button class="btn btn-secondary" type="button" onclick="useExample('${escapeHtml(item.path)}', '${escapeHtml(item.name)}')">填入执行表单</button>
    </article>
  `).join('');
}

async function loadRunsPage(options = {}) {
  try {
    const preserveActionStatus = Boolean(options.preserveActionStatus);
    runsOverview = await fetchJson('/api/overview');
    document.getElementById('runOverviewCards').innerHTML = buildRunOverviewCards(runsOverview);
    renderExamples(runsOverview.examples || []);
    renderRecentRuns(runsOverview.recent_runs || []);
    renderTerminalHistory();
    if (runsOverview.default_suite?.path) {
      document.getElementById('suitePath').value = runsOverview.default_suite.path;
    }
    const firstEnabledTarget = (runsOverview.targets || []).find((item) => item.enabled)?.name || 'local';
    document.getElementById('terminalTargetProfile').value = firstEnabledTarget;
    if (!preserveActionStatus) {
      setStatus('actionStatus', '执行中心已准备好。', 'ok');
    }
  } catch (error) {
    setStatus('actionStatus', error.message || String(error), 'err');
  }
}

async function validatePlan() {
  try {
    const result = await postAction('validate-steps', {test_steps: document.getElementById('testStepsPath').value.trim()});
    document.getElementById('actionOutput').textContent = prettyJson(result);
    setStatus('actionStatus', `校验完成: ${result.name} / ${result.step_count} steps`, 'ok');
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
    rememberRunCommands(result, '单个 plan');
    setStatus('actionStatus', `单 plan 执行完成: ${Boolean(result.success)}`, result.success ? 'ok' : 'warn');
    await loadRunsPage({preserveActionStatus: true});
  } catch (error) {
    setStatus('actionStatus', error.message || String(error), 'err');
  }
}

async function runSuite() {
  try {
    const result = await postAction('run-suite', {suite: document.getElementById('suitePath').value.trim()});
    document.getElementById('actionOutput').textContent = prettyJson(result);
    setStatus('actionStatus', `suite 执行完成: ${Boolean(result.passed)}`, result.passed ? 'ok' : 'warn');
    await loadRunsPage({preserveActionStatus: true});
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
    rememberRunCommands(result, `case ${result.case?.id || ''}`);
    setStatus('actionStatus', `case 执行完成: ${Boolean(result.matched_expectation)}`, result.matched_expectation ? 'ok' : 'warn');
    await loadRunsPage({preserveActionStatus: true});
  } catch (error) {
    setStatus('actionStatus', error.message || String(error), 'err');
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
    if (result.path) {
      document.getElementById('testStepsPath').value = result.path;
    }
  } catch (error) {
    setStatus('actionStatus', error.message || String(error), 'err');
  }
}

async function runTerminalCommand() {
  try {
    const envText = document.getElementById('terminalEnv').value.trim();
    const envPayload = envText ? tryParseJson(envText, null) : {};
    if (envText && !envPayload) {
      throw new Error('环境变量 JSON 格式错误');
    }
    const result = await postAction('run-shell-command', {
      command: document.getElementById('terminalCommand').value.trim(),
      cwd: document.getElementById('terminalCwd').value.trim(),
      target_profile: document.getElementById('terminalTargetProfile').value.trim() || 'local',
      timeout: Number(document.getElementById('terminalTimeout').value || 30),
      env: envPayload || {},
    });
    prependTerminalEntries([
      {
        id: result.id || `terminal-${Date.now()}`,
        title: '网页终端命令',
        source: `terminal ${result.target_profile || 'local'}`,
        success: Boolean(result.success),
        exitCode: result.exit_code,
        command: result.command || document.getElementById('terminalCommand').value.trim(),
        stdout: result.stdout || '',
        stderr: result.stderr || '',
        workingDir: result.working_dir || '',
        targetProfile: result.target_profile || 'local',
        executor: result.executor || 'local',
        durationSeconds: result.duration_seconds,
        attempt: result.attempt,
        reason: result.reason || '',
      },
    ]);
    document.getElementById('actionOutput').textContent = prettyJson(result);
    setStatus('terminalStatus', `命令执行完成，exit=${result.exit_code}`, result.success ? 'ok' : 'warn');
  } catch (error) {
    setStatus('terminalStatus', error.message || String(error), 'err');
  }
}

function clearTerminalHistory() {
  terminalHistory = [];
  saveTerminalHistory();
  renderTerminalHistory();
  setStatus('terminalStatus', '终端回放已清空。', 'ok');
}

window.useExample = useExample;
window.validatePlan = validatePlan;
window.runPlan = runPlan;
window.runSuite = runSuite;
window.runCase = runCase;
window.generatePlan = generatePlan;
window.runTerminalCommand = runTerminalCommand;
window.clearTerminalHistory = clearTerminalHistory;
window.loadRunsPage = loadRunsPage;

window.addEventListener('DOMContentLoaded', loadRunsPage);