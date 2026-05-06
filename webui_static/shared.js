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

window.addEventListener('DOMContentLoaded', initThemeSelector);