let modelState = [];
const MODEL_STATE_KEY = 'autoexecra-models-state-v1';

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

function loadModelPageState() {
  return loadStoredJson(MODEL_STATE_KEY, null);
}

function persistModelPageState() {
  const routingMode = document.getElementById('routingMode');
  const manualSelect = document.getElementById('manualSelect');
  saveStoredJson(MODEL_STATE_KEY, {
    routing: {
      mode: routingMode ? routingMode.value : 'manual',
      selected_level: Number(manualSelect ? manualSelect.value : modelState[0]?.level || 1),
    },
    payload: buildPayload(),
  });
}

function applyTheme(themeId) {
  const selected = THEMES.some((theme) => theme.id === themeId) ? themeId : 'aurora';
  document.documentElement.dataset.theme = selected;
  const select = document.getElementById('themeSelect');
  if (select && select.value !== selected) {
    select.value = selected;
  }
  try {
    localStorage.setItem('autoexecra-theme', selected);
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
    preferred = localStorage.getItem('autoexecra-theme') || preferred;
  } catch (_) {
    // ignore storage errors
  }
  applyTheme(preferred);
  select.addEventListener('change', (event) => applyTheme(event.target.value));
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
}

async function fetchJson(url, options) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.ok === false) {
    throw new Error(data.error || data.result?.error || `请求失败: ${response.status}`);
  }
  return data;
}

function setResult(message, kind = '') {
  const box = document.getElementById('saveResult');
  box.className = `status-line ${kind}`.trim();
  box.textContent = message;
}

function syncModelStateFromInputs() {
  modelState = modelState.map((item) => ({
    ...item,
    name: document.getElementById(`name-${item.level}`)?.value?.trim() || item.name,
    provider: document.getElementById(`provider-${item.level}`)?.value?.trim() || '',
    model: document.getElementById(`model-${item.level}`)?.value?.trim() || '',
    base_url: document.getElementById(`base_url-${item.level}`)?.value?.trim() || '',
    api_key: document.getElementById(`api_key-${item.level}`)?.value ?? '',
    api_key_env: document.getElementById(`api_key_env-${item.level}`)?.value?.trim() || '',
    temperature: Number(document.getElementById(`temperature-${item.level}`)?.value || 0.1),
    max_tokens: Number(document.getElementById(`max_tokens-${item.level}`)?.value || 8192),
    enable_thinking: !!document.getElementById(`thinking-${item.level}`)?.checked,
    included_in_auto: !!document.getElementById(`auto-${item.level}`)?.checked,
  }));
}

function refreshManualOptions() {
  const select = document.getElementById('manualSelect');
  const previous = select.value;
  if (!modelState.length) {
    select.innerHTML = '<option value="">暂无模型</option>';
    return;
  }
  select.innerHTML = modelState.map((item) => {
    const fallbackName = 'Model ' + item.level;
    return `<option value="${item.level}">level${item.level} · ${escapeHtml(item.name || fallbackName)}</option>`;
  }).join('');
  if ([...select.options].some((option) => option.value === previous)) {
    select.value = previous;
  }
}

function updateRoutingSummary() {
  syncModelStateFromInputs();
  refreshManualOptions();
  const summary = document.getElementById('routingSummary');
  const mode = document.getElementById('routingMode').value;
  const manualLevel = document.getElementById('manualSelect').value || (modelState[0] ? String(modelState[0].level) : '');
  const autoLevels = modelState.filter((item) => item.included_in_auto).map((item) => `level${item.level}`);
  summary.className = 'status-line ok';
  summary.textContent = mode === 'manual'
    ? `manual 模式：固定使用 ${manualLevel ? 'level' + manualLevel : '未选择模型'}`
    : `auto 模式：按顺序尝试 ${autoLevels.length ? autoLevels.join(' → ') : '未选择任何模型'}`;
  persistModelPageState();
}

function renderModels() {
  const container = document.getElementById('modelList');
  if (!modelState.length) {
    container.innerHTML = '<div class="status-line warn">当前没有模型配置，请先新增模型。</div>';
    refreshManualOptions();
    updateRoutingSummary();
    return;
  }
  container.innerHTML = modelState.map((item, index) => {
    const fallbackName = 'Model ' + item.level;
    return `
      <details ${index === 0 ? 'open' : ''}>
        <summary>
          <div class="summary-main">
            <div class="summary-title">level${item.level} · ${escapeHtml(item.name || fallbackName)}</div>
            <div class="summary-sub">${escapeHtml(item.provider || '未填写 provider')} · ${escapeHtml(item.model || '未填写 model')}</div>
          </div>
          <div class="chip-row">
            ${item.included_in_auto ? '<span class="chip">AUTO</span>' : ''}
            ${item.enable_thinking ? '<span class="chip">THINKING</span>' : ''}
          </div>
        </summary>
        <div class="details-body">
          <div class="grid-3">
            <div class="field"><label>显示名称</label><input id="name-${item.level}" value="${escapeHtml(item.name || '')}" oninput="updateRoutingSummary()"></div>
            <div class="field"><label>provider</label><input id="provider-${item.level}" value="${escapeHtml(item.provider || '')}" oninput="updateRoutingSummary()"></div>
            <div class="field"><label>model</label><input id="model-${item.level}" value="${escapeHtml(item.model || '')}" oninput="updateRoutingSummary()"></div>
          </div>
          <div class="grid-2">
            <div class="field"><label>base_url</label><input id="base_url-${item.level}" value="${escapeHtml(item.base_url || '')}" oninput="persistModelPageState()"></div>
            <div class="field"><label>api_key（明文）</label><input id="api_key-${item.level}" type="text" value="${escapeHtml(item.api_key || '')}" oninput="persistModelPageState()"></div>
          </div>
          <div class="grid-3">
            <div class="field"><label>api_key_env（可选）</label><input id="api_key_env-${item.level}" value="${escapeHtml(item.api_key_env || '')}" oninput="persistModelPageState()"></div>
            <div class="field"><label>temperature</label><input id="temperature-${item.level}" type="number" step="0.1" value="${escapeHtml(item.temperature ?? 0.1)}" oninput="persistModelPageState()"></div>
            <div class="field"><label>max_tokens</label><input id="max_tokens-${item.level}" type="number" step="1" value="${escapeHtml(item.max_tokens ?? 8192)}" oninput="persistModelPageState()"></div>
          </div>
          <div class="check-row">
            <label class="switch"><input id="thinking-${item.level}" type="checkbox" ${item.enable_thinking ? 'checked' : ''} onchange="persistModelPageState()"> 启用 thinking</label>
            <label class="switch"><input id="auto-${item.level}" type="checkbox" ${item.included_in_auto ? 'checked' : ''} onchange="updateRoutingSummary()"> 自动模式候选</label>
          </div>
          <div style="display:flex;gap:10px;flex-wrap:wrap;">
            <button class="btn btn-secondary" type="button" onclick="moveModel(${item.level}, -1)">上移</button>
            <button class="btn btn-secondary" type="button" onclick="moveModel(${item.level}, 1)">下移</button>
            <button class="btn btn-secondary" type="button" onclick="testModel(${item.level})">测试此模型</button>
            <button class="btn btn-danger" type="button" onclick="removeModel(${item.level})">删除模型</button>
          </div>
          <pre id="test-${item.level}">等待测试。</pre>
        </div>
      </details>`;
  }).join('');
  refreshManualOptions();
  updateRoutingSummary();
}

function normalizePayloadToState(payload) {
  if (!payload || !Array.isArray(payload.models)) {
    return null;
  }
  return {
    routing: {
      mode: payload.routing?.mode || 'manual',
      selected_level: Number(payload.routing?.selected_level || payload.models[0]?.level || 1),
      auto_levels: Array.isArray(payload.routing?.auto_levels) ? payload.routing.auto_levels.map((item) => Number(item)) : [],
    },
    models: payload.models.map((item) => ({...item})),
  };
}

async function loadModels() {
  const data = await fetchJson('/api/models');
  const stored = normalizePayloadToState(loadModelPageState()?.payload);
  const source = stored || normalizePayloadToState(data) || {routing: {mode: 'manual', selected_level: 1, auto_levels: []}, models: []};
  modelState = Array.isArray(source.models) ? source.models.map((item) => ({ ...item })) : [];
  document.getElementById('routingMode').value = source.routing?.mode || 'manual';
  renderModels();
  if (modelState.length) {
    document.getElementById('manualSelect').value = String(source.routing?.selected_level || modelState[0].level || 1);
  }
  updateRoutingSummary();
  setResult('模型配置已加载。', 'ok');
}

function addModel() {
  syncModelStateFromInputs();
  const used = new Set(modelState.map((item) => Number(item.level)));
  let nextLevel = 1;
  while (used.has(nextLevel)) nextLevel += 1;
  modelState.push({
    level: nextLevel,
    key: `level${nextLevel}`,
    name: `Model ${nextLevel}`,
    provider: '',
    model: '',
    base_url: '',
    api_key: '',
    api_key_env: '',
    temperature: 0.1,
    max_tokens: 8192,
    enable_thinking: false,
    included_in_auto: true,
    selected: false,
  });
  renderModels();
  persistModelPageState();
}

function removeModel(level) {
  syncModelStateFromInputs();
  if (modelState.length <= 1) {
    setResult('至少保留一个模型。', 'warn');
    return;
  }
  modelState = modelState.filter((item) => item.level !== level);
  renderModels();
  persistModelPageState();
}

function moveModel(level, offset) {
  syncModelStateFromInputs();
  const index = modelState.findIndex((item) => item.level === level);
  const target = index + offset;
  if (index < 0 || target < 0 || target >= modelState.length) {
    return;
  }
  const [item] = modelState.splice(index, 1);
  modelState.splice(target, 0, item);
  renderModels();
  persistModelPageState();
}

function buildPayload() {
  syncModelStateFromInputs();
  return {
    routing: {
      mode: document.getElementById('routingMode').value,
      selected_level: Number(document.getElementById('manualSelect').value || modelState[0]?.level || 1),
      auto_levels: modelState.filter((item) => item.included_in_auto).map((item) => Number(item.level)),
    },
    models: modelState.map((item) => ({
      level: Number(item.level),
      name: item.name,
      provider: item.provider,
      model: item.model,
      base_url: item.base_url,
      api_key: item.api_key,
      api_key_env: item.api_key_env,
      temperature: Number(item.temperature || 0.1),
      max_tokens: Number(item.max_tokens || 8192),
      enable_thinking: !!item.enable_thinking,
      included_in_auto: !!item.included_in_auto,
    })),
  };
}

async function saveModels() {
  try {
    const data = await fetchJson('/api/models', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(buildPayload()),
    });
    modelState = Array.isArray(data.models) ? data.models.map((item) => ({ ...item })) : [];
    document.getElementById('routingMode').value = data.routing?.mode || 'manual';
    renderModels();
    if (modelState.length) {
      document.getElementById('manualSelect').value = String(data.routing?.selected_level || modelState[0].level || 1);
    }
    updateRoutingSummary();
    persistModelPageState();
    setResult('配置已保存并立即生效。', 'ok');
  } catch (error) {
    setResult(error.message || String(error), 'err');
  }
}

async function testModel(level) {
  syncModelStateFromInputs();
  const box = document.getElementById(`test-${level}`);
  box.textContent = '正在请求远端模型，请稍候...';
  try {
    const data = await fetchJson('/api/models/test', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ level }),
    });
    const result = data.result || {};
    box.textContent = [
      `success: ${String(result.success)}`,
      `response_received: ${String(result.response_received)}`,
      `name: ${result.name || ''}`,
      `content: ${result.content || ''}`,
      result.error ? `error: ${result.error}` : '',
      result.exact_match === false ? 'note: 模型已响应，但未严格返回 AUTOEXECRA_OK。' : '',
    ].filter(Boolean).join('\n');
  } catch (error) {
    box.textContent = `error: ${error.message || String(error)}`;
  }
}

window.addEventListener('DOMContentLoaded', () => {
  initThemeSelector();
  document.getElementById('routingMode')?.addEventListener('change', persistModelPageState);
  document.getElementById('manualSelect')?.addEventListener('change', persistModelPageState);
  loadModels().catch((error) => setResult(error.message || String(error), 'err'));
});
