let activeSessionId = 'main';
let activeTaskId = null;
let activeTaskSessionId = null;
let activeTaskSnapshot = null;
const CHAT_STATE_KEY = 'autoexecra-chat-state-v1';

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

function loadChatState() {
  return loadStoredJson(CHAT_STATE_KEY, {
    activeSessionId: 'main',
    draftMessage: '',
  });
}

function persistChatState(patch) {
  const next = {
    ...loadChatState(),
    ...patch,
  };
  saveStoredJson(CHAT_STATE_KEY, next);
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

function formatTimestamp(value) {
  if (!value) {
    return '';
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return String(value);
  }
  return date.toLocaleString();
}

function closeAllMenus() {
  document.querySelectorAll('.session-menu').forEach(menu => menu.remove());
}

function toggleSessionMenu(event, sessionId, sessionName) {
  event.stopPropagation();
  const existingMenu = document.querySelector('.session-menu');
  if (existingMenu) {
    existingMenu.remove();
    return;
  }
  const button = event.currentTarget;
  const rect = button.getBoundingClientRect();
  const menu = document.createElement('div');
  menu.className = 'session-menu';
  menu.innerHTML = `
    <button class="session-menu-item" onclick="closeAllMenus(); renameSession('${escapeHtml(sessionId)}', '${escapeHtml(sessionName)}')">
      <span>✏️</span>
      <span>重命名</span>
    </button>
    <button class="session-menu-item session-menu-delete" onclick="closeAllMenus(); deleteSession('${escapeHtml(sessionId)}')">
      <span>🗑️</span>
      <span>删除</span>
    </button>`;
  menu.style.position = 'fixed';
  menu.style.left = rect.left + 'px';
  menu.style.top = (rect.bottom + 4) + 'px';
  document.body.appendChild(menu);
  setTimeout(() => {
    document.addEventListener('click', closeAllMenus, {once: true});
  }, 0);
}

async function fetchJson(url, options) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.ok === false) {
    throw new Error(data.error || `请求失败: ${response.status}`);
  }
  return data;
}

function renderMessage(message) {
  const isUser = message.role === 'user';
  const role = isUser ? '用户' : '助手';
  const side = isUser ? 'user' : 'assistant';
  const avatar = isUser ? '我' : 'AI';
  return `
    <article class="chat-row ${side}">
      ${isUser ? '' : '<div class="avatar assistant">' + avatar + '</div>'}
      <div class="bubble ${side}">
        <div class="bubble-meta">
          <strong>${role}</strong>
          <span>${escapeHtml(formatTimestamp(message.created_at || message.timestamp || ''))}</span>
        </div>
        <div style="white-space:pre-wrap;line-height:1.7;word-break:break-word;">${escapeHtml(message.content || '')}</div>
      </div>
      ${isUser ? '<div class="avatar user">' + avatar + '</div>' : ''}
    </article>`;
}

function renderTaskBubble(task) {
  const events = (task?.events || []).map((event) => {
    const typeClass = event.type === 'error' ? 'error' : '';
    return `<div class="process-line ${typeClass}">${escapeHtml(event.message || '')}</div>`;
  }).join('');
  const title = task?.state === 'running' ? '执行中' : (task?.state === 'completed' ? '执行过程' : '执行失败');
  return `
    <article id="liveTaskBubble" class="chat-row assistant">
      <div class="avatar assistant">AI</div>
      <div class="bubble assistant process">
        <div class="bubble-meta">
          <strong>${title}</strong>
          <span>${escapeHtml(formatTimestamp(task?.updated_at || task?.created_at || ''))}</span>
        </div>
        <div class="process-log">${events || '<div class="process-line">已开始处理，请稍候...</div>'}</div>
      </div>
    </article>`;
}

function renderTaskBubbleIfNeeded() {
  if (!activeTaskSnapshot || activeTaskSessionId !== activeSessionId) {
    return;
  }
  const box = document.getElementById('chatMessages');
  const existing = document.getElementById('liveTaskBubble');
  const html = renderTaskBubble(activeTaskSnapshot);
  if (existing) {
    existing.outerHTML = html;
  } else {
    box.insertAdjacentHTML('beforeend', html);
  }
  box.scrollTop = box.scrollHeight;
}

function clearTaskBubble() {
  document.getElementById('liveTaskBubble')?.remove();
}

function setComposerBusy(isBusy) {
  const input = document.getElementById('messageInput');
  const buttons = document.querySelectorAll('.composer-actions .btn');
  if (input) {
    input.disabled = isBusy;
  }
  buttons.forEach((button) => {
    button.disabled = isBusy;
  });
}

async function loadStatus() {
  const data = await fetchJson('/api/status');
  const box = document.getElementById('statusBox');
  const chips = document.getElementById('statusChips');
  const routing = data.models?.routing || {};
  box.className = 'status-line ok';
  box.textContent = `网关 ${data.gateway.host}:${data.gateway.port}\n模式: ${routing.mode || 'manual'}\n当前模型: level${routing.selected_level || 1}`;
  chips.innerHTML = `
    <div class="chip">会话 ${data.sessions?.length || 0}</div>
    <div class="chip">模型 ${data.models?.models?.length || 0}</div>
    <div class="chip">工作目录 ${escapeHtml(data.app?.workspace_root || '.')}</div>`;
}

async function loadSessions() {
  const data = await fetchJson('/api/sessions');
  const container = document.getElementById('sessionList');
  const sessions = data.sessions || [];
  if (!sessions.length) {
    container.innerHTML = '<div class="helper">暂无会话，点击上方按钮创建新会话。</div>';
    return sessions;
  }
  container.innerHTML = sessions.map((item) => `
    <div class="session-item-wrapper ${item.id === activeSessionId ? 'active' : ''}">
      <button class="btn btn-secondary session-item" onclick="openSession('${escapeHtml(item.id)}')">
        <span style="display:grid;gap:4px;">
          <strong>${escapeHtml(item.name || item.id)}</strong>
          <span style="font-size:12px;color:var(--muted);">消息 ${item.message_count || 0} · 记忆 ${item.memory_count || 0}</span>
        </span>
      </button>
      <button class="btn-icon session-menu-btn" onclick="toggleSessionMenu(event, '${escapeHtml(item.id)}', '${escapeHtml(item.name || item.id)}')" title="更多操作">
        <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor">
          <circle cx="8" cy="3" r="1.5"/>
          <circle cx="8" cy="8" r="1.5"/>
          <circle cx="8" cy="13" r="1.5"/>
        </svg>
      </button>
    </div>`).join('');
  return sessions;
}

async function openSession(sessionId) {
  activeSessionId = sessionId;
  persistChatState({activeSessionId});
  const data = await fetchJson(`/api/sessions/${encodeURIComponent(sessionId)}`);
  const sessionName = data.name || sessionId;
  document.getElementById('activeSessionBadge').textContent = `会话：${sessionName}`;
  const messages = data.messages || [];
  const box = document.getElementById('chatMessages');
  box.innerHTML = messages.length ? messages.map(renderMessage).join('') : '<div class="helper">当前会话还没有消息。</div>';
  renderTaskBubbleIfNeeded();
  box.scrollTop = box.scrollHeight;
  await loadSessions();
}

async function createSession() {
  const name = prompt('请输入会话名称（留空将自动生成）：');
  if (name === null) {
    return; // User cancelled
  }
  try {
    const data = await fetchJson('/api/sessions', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({name: name.trim() || undefined}),
    });
    const sessionId = data.session?.id;
    if (!sessionId) {
      throw new Error('新增会话失败');
    }
    await openSession(sessionId);
  } catch (error) {
    const box = document.getElementById('statusBox');
    box.className = 'status-line err';
    box.textContent = error.message || String(error);
  }
}

async function renameSession(sessionId, currentName) {
  const name = prompt('请输入新的会话名称：', currentName);
  if (name === null || name.trim() === currentName) {
    return; // User cancelled or no change
  }
  try {
    await fetchJson(`/api/sessions/${encodeURIComponent(sessionId)}`, {
      method: 'PATCH',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({name: name.trim()}),
    });
    await loadSessions();
    if (sessionId === activeSessionId) {
      document.getElementById('activeSessionBadge').textContent = `会话：${name.trim() || sessionId}`;
    }
  } catch (error) {
    const box = document.getElementById('statusBox');
    box.className = 'status-line err';
    box.textContent = error.message || String(error);
  }
}

async function deleteSession(sessionId) {
  if (sessionId === 'main') {
    alert('主会话不能删除');
    return;
  }
  if (!confirm('确认删除该会话吗？删除后无法恢复。')) {
    return;
  }
  try {
    await fetchJson(`/api/sessions/${encodeURIComponent(sessionId)}`, {
      method: 'DELETE',
    });
    if (sessionId === activeSessionId) {
      await openSession('main');
    }
    await loadSessions();
  } catch (error) {
    const box = document.getElementById('statusBox');
    box.className = 'status-line err';
    box.textContent = error.message || String(error);
  }
}

async function exportActiveSession() {
  try {
    const response = await fetch(`/api/sessions/${encodeURIComponent(activeSessionId)}/export`);
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw new Error(payload.error || `导出失败: ${response.status}`);
    }
    const blob = await response.blob();
    const link = document.createElement('a');
    const url = URL.createObjectURL(blob);
    link.href = url;
    link.download = `${activeSessionId}.autoexecra-session.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  } catch (error) {
    const box = document.getElementById('statusBox');
    box.className = 'status-line err';
    box.textContent = error.message || String(error);
  }
}

function triggerImportSession() {
  document.getElementById('sessionImportInput')?.click();
}

async function importSessionFromFile(file) {
  const text = await file.text();
  const bundle = JSON.parse(text);
  const data = await fetchJson('/api/sessions/import', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({bundle}),
  });
  await loadSessions();
  await openSession(data.session?.id || activeSessionId);
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function pollTask(taskId) {
  while (activeTaskId === taskId) {
    const data = await fetchJson(`/api/agent/tasks/${encodeURIComponent(taskId)}`);
    activeTaskSnapshot = data.task;
    renderTaskBubbleIfNeeded();
    if (data.task?.state === 'completed') {
      activeTaskId = null;
      setComposerBusy(false);
      await loadSessions();
      if (activeSessionId === activeTaskSessionId && data.task?.result?.content) {
        const box = document.getElementById('chatMessages');
        box.insertAdjacentHTML('beforeend', renderMessage({
          role: 'assistant',
          content: data.task.result.content,
          timestamp: data.task.updated_at || new Date().toISOString(),
        }));
        box.scrollTop = box.scrollHeight;
      }
      return;
    }
    if (data.task?.state === 'failed') {
      activeTaskId = null;
      setComposerBusy(false);
      renderTaskBubbleIfNeeded();
      throw new Error(data.task?.result?.error || '处理失败');
    }
    await sleep(900);
  }
}

async function submitMessage() {
  const input = document.getElementById('messageInput');
  const box = document.getElementById('chatMessages');
  const message = input.value.trim();
  if (!message) {
    input.focus();
    return;
  }
  try {
    if (activeTaskId) {
      throw new Error('当前有消息正在处理中，请等待完成。');
    }
    input.value = '';
    persistChatState({draftMessage: ''});
    box.insertAdjacentHTML('beforeend', renderMessage({role: 'user', content: message, timestamp: new Date().toLocaleString()}));
    activeTaskSessionId = activeSessionId;
    activeTaskSnapshot = {
      state: 'running',
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
      events: [{type: 'start', message: '消息已发送，准备执行。'}],
    };
    renderTaskBubbleIfNeeded();
    setComposerBusy(true);
    box.scrollTop = box.scrollHeight;
    const result = await fetchJson('/api/agent/tasks', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({session_id: activeSessionId, message}),
    });
    activeTaskId = result.task?.id || null;
    activeTaskSnapshot = result.task || activeTaskSnapshot;
    renderTaskBubbleIfNeeded();
    await pollTask(activeTaskId);
  } catch (error) {
    activeTaskId = null;
    setComposerBusy(false);
    box.insertAdjacentHTML('beforeend', `<article class="chat-row assistant"><div class="avatar assistant">AI</div><div class="bubble error">${escapeHtml(error.message || String(error))}</div></article>`);
    box.scrollTop = box.scrollHeight;
  }
}

async function refreshAll() {
  await loadStatus();
  const sessions = await loadSessions();
  const availableIds = new Set((sessions || []).map((item) => item.id));
  if (!availableIds.has(activeSessionId)) {
    activeSessionId = availableIds.has('main') ? 'main' : ((sessions && sessions[0] && sessions[0].id) || 'main');
    persistChatState({activeSessionId});
  }
  await openSession(activeSessionId);
}

window.addEventListener('DOMContentLoaded', () => {
  const chatState = loadChatState();
  if (chatState.activeSessionId) {
    activeSessionId = chatState.activeSessionId;
  }
  initThemeSelector();
  const input = document.getElementById('messageInput');
  if (input) {
    input.value = chatState.draftMessage || '';
  }
  document.getElementById('messageInput')?.addEventListener('keydown', (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
      submitMessage();
    }
  });
  document.getElementById('messageInput')?.addEventListener('input', (event) => {
    persistChatState({draftMessage: event.target.value || ''});
  });
  document.getElementById('sessionImportInput')?.addEventListener('change', async (event) => {
    const file = event.target.files && event.target.files[0];
    if (!file) {
      return;
    }
    try {
      await importSessionFromFile(file);
    } catch (error) {
      const box = document.getElementById('statusBox');
      box.className = 'status-line err';
      box.textContent = error.message || String(error);
    } finally {
      event.target.value = '';
    }
  });

  refreshAll().catch((error) => {
    const box = document.getElementById('statusBox');
    box.className = 'status-line err';
    box.textContent = error.message || String(error);
  });
});
