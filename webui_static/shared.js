const THEMES = [
  {id: 'aurora', name: '极光云幕'},
  {id: 'win7-glass', name: 'Win7 半透明玻璃'},
  {id: 'midnight-neon', name: '午夜霓虹'},
  {id: 'sakura-blush', name: '樱雾粉境'},
  {id: 'forest-mist', name: '森屿薄雾'},
  {id: 'sunset-ember', name: '落日余烬'},
  {id: 'ocean-breeze', name: '海盐清风'},
  {id: 'violet-luxe', name: '紫曜奢夜'},
  {id: 'graphite-pro', name: '石墨专业'},
  {id: 'mint-terminal', name: '薄荷终端'},
  {id: 'desert-mirage', name: '沙漠幻昼'},
  {id: 'ink-wash', name: '水墨留白'},
  {id: 'citrus-pop', name: '柑橘波普'},
  {id: 'copper-industrial', name: '铜械工坊'},
  {id: 'polar-day', name: '极昼冰原'},
  {id: 'ruby-theater', name: '红幕剧场'},
  {id: 'cyber-grid', name: '赛博网格'},
  {id: 'ivory-jade', name: '象牙青玉'},
  {id: 'retro-arcade', name: '复古街机'},
  {id: 'maple-study', name: '枫糖书房'},
];

const APP_TABS = [
  {id: 'dashboard', href: '/', name: '总览'},
  {id: 'cases', href: '/cases', name: '测试 Case'},
  {id: 'runs', href: '/runs', name: '执行中心'},
  {id: 'reports', href: '/reports', name: '报告查看'},
  {id: 'chat', href: '/chat', name: 'Agent 会话'},
  {id: 'models', href: '/models', name: '模型配置'},
  {id: 'settings', href: '/settings', name: '系统配置'},
];

function loadStoredJson(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) {
      return fallback;
    }
    return JSON.parse(raw);
  } catch (_) {
    return fallback;
  }
}

function saveStoredJson(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch (_) {
    // ignore storage errors
  }
}

function applyTheme(themeId) {
  const selected = THEMES.some((theme) => theme.id === themeId) ? themeId : 'aurora';
  document.documentElement.dataset.theme = selected;
  const select = document.getElementById('themeSelect');
  if (select && select.value !== selected) {
    select.value = selected;
  }
  try {
    localStorage.setItem('embedded-agent-theme', selected);
  } catch (_) {
    // ignore storage errors
  }
}

function initThemeSelector() {
  const select = document.getElementById('themeSelect');
  if (!select) {
    return;
  }
  select.innerHTML = THEMES.map((theme) => `<option value="${theme.id}">${theme.name}</option>`).join('');
  let preferred = 'aurora';
  try {
    preferred = localStorage.getItem('embedded-agent-theme') || preferred;
  } catch (_) {
    // ignore storage errors
  }
  applyTheme(preferred);
  select.addEventListener('change', (event) => applyTheme(event.target.value));
}

function initAppTabs() {
  const host = document.getElementById('appTabs');
  if (!host) {
    return;
  }
  const current = document.body.dataset.page || 'dashboard';
  host.innerHTML = APP_TABS.map((tab) => `
    <a class="app-tab ${tab.id === current ? 'active' : ''}" href="${tab.href}">${tab.name}</a>
  `).join('');
}

async function fetchJson(url, options) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.ok === false) {
    throw new Error(data.error || `请求失败: ${response.status}`);
  }
  return data;
}

async function postAction(action, payload = {}) {
  return fetchJson('/api/run', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({action, ...payload}),
  });
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
}

function prettyJson(value) {
  return JSON.stringify(value, null, 2);
}

function tryParseJson(text, fallback = {}) {
  const raw = String(text || '').trim();
  if (!raw) {
    return fallback;
  }
  try {
    return JSON.parse(raw);
  } catch (_) {
    return fallback;
  }
}

function splitCsv(value) {
  return String(value || '').split(',').map((item) => item.trim()).filter(Boolean);
}

function setStatus(id, message, kind = '') {
  const target = document.getElementById(id);
  if (!target) {
    return;
  }
  target.className = `status-line ${kind}`.trim();
  target.textContent = message;
}

function fillJsonTextarea(id, value) {
  const target = document.getElementById(id);
  if (!target) {
    return;
  }
  target.value = prettyJson(value || {});
}

function readJsonTextarea(id) {
  const target = document.getElementById(id);
  if (!target) {
    return {};
  }
  const raw = target.value.trim();
  return raw ? JSON.parse(raw) : {};
}

function renderPills(values) {
  if (!values || !values.length) {
    return '<span class="helper">无</span>';
  }
  return values.map((value) => `<span class="pill">${escapeHtml(value)}</span>`).join('');
}

function renderPath(value) {
  return value ? `<code>${escapeHtml(value)}</code>` : '<span class="helper">无</span>';
}

function formatDateTime(value) {
  if (!value) {
    return '未知时间';
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return String(value);
  }
  return parsed.toLocaleString('zh-CN', {hour12: false});
}

function shortText(value, limit = 140) {
  const raw = String(value ?? '').trim();
  if (raw.length <= limit) {
    return raw;
  }
  return `${raw.slice(0, limit - 1)}...`;
}

function extractStepResults(payload) {
  if (Array.isArray(payload?.result?.raw?.test_result?.step_results)) {
    return payload.result.raw.test_result.step_results;
  }
  if (Array.isArray(payload?.raw?.test_result?.step_results)) {
    return payload.raw.test_result.step_results;
  }
  return [];
}

function buildTerminalEntriesFromSteps(steps, source = '') {
  if (!Array.isArray(steps)) {
    return [];
  }
  return steps.map((step, index) => ({
    id: step.id || `${source || 'step'}-${index + 1}`,
    title: step.name || step.id || `步骤 ${index + 1}`,
    source,
    success: Boolean(step.passed),
    exitCode: step.exit_code,
    command: step.command || '',
    stdout: step.stdout || '',
    stderr: step.stderr || '',
    workingDir: step.working_dir || '',
    targetProfile: step.target_profile || 'local',
    executor: step.executor || 'local',
    durationSeconds: step.duration_seconds,
    attempt: step.attempt,
    reason: step.reason || '',
  }));
}

function renderTerminalEntries(entries, emptyText = '暂无终端记录。') {
  if (!entries || !entries.length) {
    return `<div class="helper">${escapeHtml(emptyText)}</div>`;
  }
  return entries.map((entry) => {
    const chips = [
      entry.source,
      entry.executor,
      entry.targetProfile,
      entry.workingDir,
      Number.isFinite(entry.exitCode) ? `exit=${entry.exitCode}` : '',
      Number.isFinite(entry.durationSeconds) ? `${entry.durationSeconds.toFixed(3)}s` : '',
      entry.attempt ? `attempt ${entry.attempt}` : '',
    ].filter(Boolean);
    return `
      <article class="terminal-entry ${entry.success ? 'ok' : 'warn'}">
        <div class="terminal-head">
          <div>
            <h4>${escapeHtml(entry.title || '命令输出')}</h4>
            <div class="terminal-meta">${renderPills(chips)}</div>
          </div>
          <span class="chip">${entry.success ? 'SUCCESS' : 'NONZERO'}</span>
        </div>
        <pre class="terminal-command">${escapeHtml(entry.command || '')}</pre>
        ${entry.reason ? `<div class="helper">${escapeHtml(entry.reason)}</div>` : ''}
        <div class="terminal-streams">
          <div>
            <div class="helper">stdout</div>
            <pre class="terminal-stream">${escapeHtml(entry.stdout || '')}</pre>
          </div>
          <div>
            <div class="helper">stderr</div>
            <pre class="terminal-stream ${entry.stderr ? 'has-error' : ''}">${escapeHtml(entry.stderr || '')}</pre>
          </div>
        </div>
      </article>
    `;
  }).join('');
}

window.addEventListener('DOMContentLoaded', initThemeSelector);
window.addEventListener('DOMContentLoaded', initAppTabs);