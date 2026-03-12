const SETTINGS_STATE_KEY = 'autoexecra-runtime-settings-v1';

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

async function fetchJson(url, options) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.ok === false) {
    throw new Error(data.error || `请求失败: ${response.status}`);
  }
  return data;
}

function setResult(message, kind = '') {
  const box = document.getElementById('saveResult');
  box.className = `status-line ${kind}`.trim();
  box.textContent = message;
}

function buildPayload() {
  return {
    app: {
      name: document.getElementById('appName').value.trim() || 'autoexecra',
      default_model_level: Number(document.getElementById('defaultModelLevel').value || 1),
      max_tool_rounds: Number(document.getElementById('maxToolRounds').value || 6),
      command_timeout_seconds: Number(document.getElementById('commandTimeoutSeconds').value || 20),
      max_output_chars: Number(document.getElementById('maxOutputChars').value || 12000),
      append_board_info: !!document.getElementById('appendBoardInfo').checked,
    },
    gateway: {
      host: document.getElementById('gatewayHost').value.trim() || '0.0.0.0',
      port: Number(document.getElementById('gatewayPort').value || 8080),
      session_id: document.getElementById('gatewaySessionId').value.trim() || 'main',
      auth_token: document.getElementById('gatewayAuthToken').value || '',
    },
    log: {
      debug_mode: {
        enabled: !!document.getElementById('debugEnabled').checked,
        show_llm_prompts: !!document.getElementById('showPrompts').checked,
        show_llm_responses: !!document.getElementById('showResponses').checked,
      },
    },
  };
}

function fillForm(data) {
  document.getElementById('appName').value = data.app?.name || 'autoexecra';
  document.getElementById('defaultModelLevel').value = String(data.app?.default_model_level || 1);
  document.getElementById('maxToolRounds').value = String(data.app?.max_tool_rounds || 6);
  document.getElementById('commandTimeoutSeconds').value = String(data.app?.command_timeout_seconds || 20);
  document.getElementById('maxOutputChars').value = String(data.app?.max_output_chars || 12000);
  document.getElementById('appendBoardInfo').checked = !!data.app?.append_board_info;
  document.getElementById('gatewayHost').value = data.gateway?.host || '0.0.0.0';
  document.getElementById('gatewayPort').value = String(data.gateway?.port || 8080);
  document.getElementById('gatewaySessionId').value = data.gateway?.session_id || 'main';
  document.getElementById('gatewayAuthToken').value = data.gateway?.auth_token || '';
  document.getElementById('debugEnabled').checked = !!data.log?.debug_mode?.enabled;
  document.getElementById('showPrompts').checked = !!data.log?.debug_mode?.show_llm_prompts;
  document.getElementById('showResponses').checked = !!data.log?.debug_mode?.show_llm_responses;
}

function persistDraft() {
  saveStoredJson(SETTINGS_STATE_KEY, buildPayload());
}

async function loadSettings() {
  const data = await fetchJson('/api/settings');
  const storedDraft = loadStoredJson(SETTINGS_STATE_KEY, null);
  fillForm(storedDraft || data);
  setResult('系统配置已加载。', 'ok');
}

async function saveSettings() {
  try {
    const payload = buildPayload();
    const data = await fetchJson('/api/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
    });
    fillForm(data);
    saveStoredJson(SETTINGS_STATE_KEY, buildPayload());
    setResult('系统配置已保存。若修改了监听地址或端口，请重启服务。', 'ok');
  } catch (error) {
    setResult(error.message || String(error), 'err');
  }
}

window.addEventListener('DOMContentLoaded', () => {
  initThemeSelector();
  loadSettings().catch((error) => setResult(error.message || String(error), 'err'));
  document.querySelectorAll('input').forEach((element) => {
    element.addEventListener('input', persistDraft);
    element.addEventListener('change', persistDraft);
  });
});