const CHAT_SESSIONS_KEY = 'embedded-agent-chat-sessions';
const CHAT_ACTIVE_KEY = 'embedded-agent-chat-active';

let chatSessions = [];
let activeSessionId = '';
let chatOverview = null;

function createDefaultSession() {
  return {
    id: `session-${Date.now()}`,
    title: '主会话',
    updatedAt: new Date().toISOString(),
    messages: [
      {
        role: 'assistant',
        content: '可以直接问我测试策略、skill 组合、故障诊断建议，或者让我推荐当前 50 个回归 case 里应该优先跑哪一个。',
        timestamp: new Date().toISOString(),
      },
    ],
  };
}

function loadSessions() {
  const stored = loadStoredJson(CHAT_SESSIONS_KEY, []);
  chatSessions = Array.isArray(stored) && stored.length ? stored : [createDefaultSession()];
  activeSessionId = localStorage.getItem(CHAT_ACTIVE_KEY) || chatSessions[0].id;
  if (!chatSessions.some((item) => item.id === activeSessionId)) {
    activeSessionId = chatSessions[0].id;
  }
}

function saveSessions() {
  saveStoredJson(CHAT_SESSIONS_KEY, chatSessions);
  localStorage.setItem(CHAT_ACTIVE_KEY, activeSessionId);
}

function currentSession() {
  return chatSessions.find((item) => item.id === activeSessionId) || chatSessions[0];
}

function renderSessions() {
  const box = document.getElementById('sessionList');
  box.innerHTML = chatSessions.map((item) => `
    <article class="session-item ${item.id === activeSessionId ? 'active' : ''}" onclick="selectSession('${escapeHtml(item.id)}')">
      <h4>${escapeHtml(item.title)}</h4>
      <p>${escapeHtml((item.messages[item.messages.length - 1] || {}).content || '空会话')}</p>
      <small>${escapeHtml(new Date(item.updatedAt).toLocaleString())}</small>
    </article>
  `).join('');
}

function renderMessage(message) {
  const isUser = message.role === 'user';
  const meta = [message.model, message.routeModelKey].filter(Boolean).join(' / ');
  const suggestionButtons = (message.suggestedCases || []).map((caseId) => `<button class="btn btn-secondary" type="button" onclick="runSuggestedCase('${escapeHtml(caseId)}')">执行 ${escapeHtml(caseId)}</button>`).join('');
  return `
    <article class="chat-row ${isUser ? 'user' : 'assistant'}">
      ${isUser ? '' : '<div class="avatar assistant">AI</div>'}
      <div class="bubble ${isUser ? 'user' : 'assistant'}">
        <div class="bubble-meta">
          <strong>${isUser ? '用户' : '助手'}</strong>
          <span>${escapeHtml(new Date(message.timestamp).toLocaleString())}</span>
        </div>
        <div style="white-space:pre-wrap;line-height:1.7;word-break:break-word;">${escapeHtml(message.content)}</div>
        ${meta ? `<div class="helper">${escapeHtml(meta)}</div>` : ''}
        ${suggestionButtons ? `<div class="bubble-actions">${suggestionButtons}</div>` : ''}
      </div>
      ${isUser ? '<div class="avatar user">我</div>' : ''}
    </article>
  `;
}

function renderMessages() {
  const session = currentSession();
  document.getElementById('chatTitle').textContent = session.title;
  const box = document.getElementById('chatMessages');
  box.innerHTML = session.messages.map(renderMessage).join('');
  box.scrollTop = box.scrollHeight;
}

function setRouteBadge(text, kind = '') {
  const target = document.getElementById('chatRouteStatus');
  target.className = `badge ${kind}`.trim();
  target.textContent = text;
}

function selectSession(sessionId) {
  activeSessionId = sessionId;
  saveSessions();
  renderSessions();
  renderMessages();
  setRouteBadge('已切换会话');
}

function createSession() {
  const session = createDefaultSession();
  session.title = `会话 ${chatSessions.length + 1}`;
  chatSessions.unshift(session);
  activeSessionId = session.id;
  saveSessions();
  renderSessions();
  renderMessages();
  setRouteBadge('已新建会话', 'ok');
}

function clearComposer() {
  document.getElementById('chatInput').value = '';
}

function prefillPrompt(text) {
  document.getElementById('chatInput').value = text;
  document.getElementById('chatInput').focus();
}

async function refreshChatOverview() {
  try {
    chatOverview = await fetchJson('/api/overview');
    const suiteCases = (chatOverview.default_suite?.cases || []).slice(0, 6).map((item) => `<span class="pill">${escapeHtml(item.id)}</span>`).join('');
    const recentRuns = (chatOverview.recent_runs || []).slice(0, 4).map((item) => `
      <article class="mini-card">
        <h4>${escapeHtml(item.plan_name || item.run_id || 'run')}</h4>
        <p>${escapeHtml(item.task || '')}</p>
        <div class="chip-row"><span class="chip">${item.passed ? 'PASS' : 'FAIL'}</span></div>
      </article>
    `).join('');
    document.getElementById('chatOverviewBox').innerHTML = `
      <article class="mini-card">
        <h4>默认回归套件</h4>
        <p>${escapeHtml(chatOverview.default_suite?.name || '未找到')}</p>
        <div class="chip-row">${suiteCases || '<span class="helper">暂无 case</span>'}</div>
      </article>
      ${recentRuns || '<div class="helper">暂无最近运行。</div>'}
    `;
    setStatus('chatOverviewStatus', '会话上下文已刷新。', 'ok');
  } catch (error) {
    setStatus('chatOverviewStatus', error.message || String(error), 'err');
  }
}

async function sendMessage() {
  const input = document.getElementById('chatInput');
  const message = input.value.trim();
  if (!message) {
    return;
  }
  const session = currentSession();
  const history = session.messages.filter((item) => item.role === 'user' || item.role === 'assistant').slice(-8).map((item) => ({role: item.role, content: item.content}));
  session.messages.push({role: 'user', content: message, timestamp: new Date().toISOString()});
  session.updatedAt = new Date().toISOString();
  if (session.title === '主会话' || session.title.startsWith('会话 ')) {
    session.title = message.slice(0, 16) || session.title;
  }
  input.value = '';
  saveSessions();
  renderSessions();
  renderMessages();
  setRouteBadge('正在请求模型...', 'warn');

  try {
    const result = await postAction('agent-chat', {message, history});
    session.messages.push({
      role: 'assistant',
      content: result.message,
      timestamp: new Date().toISOString(),
      model: result.model,
      routeModelKey: result.route_model_key,
      suggestedCases: result.suggested_cases || [],
    });
    session.updatedAt = new Date().toISOString();
    saveSessions();
    renderSessions();
    renderMessages();
    setRouteBadge(`模型: ${result.model} / ${result.route_model_key}`, 'ok');
  } catch (error) {
    session.messages.push({
      role: 'assistant',
      content: `请求失败: ${error.message || String(error)}`,
      timestamp: new Date().toISOString(),
    });
    session.updatedAt = new Date().toISOString();
    saveSessions();
    renderSessions();
    renderMessages();
    setRouteBadge('请求失败', 'err');
  }
}

async function runSuggestedCase(caseId) {
  try {
    const suitePath = chatOverview?.default_suite?.path || 'catalogs/embedded_regression_suite.json';
    const result = await postAction('run-case', {suite: suitePath, case: caseId});
    const session = currentSession();
    session.messages.push({
      role: 'assistant',
      content: `case ${caseId} 已执行。matched_expectation=${result.matched_expectation}，report=${result.result?.report_file || ''}`,
      timestamp: new Date().toISOString(),
      suggestedCases: [],
    });
    session.updatedAt = new Date().toISOString();
    saveSessions();
    renderSessions();
    renderMessages();
    setRouteBadge(`已执行 ${caseId}`, result.matched_expectation ? 'ok' : 'warn');
  } catch (error) {
    setRouteBadge(`case 执行失败: ${error.message || String(error)}`, 'err');
  }
}

window.addEventListener('DOMContentLoaded', () => {
  loadSessions();
  renderSessions();
  renderMessages();
  refreshChatOverview();
  document.getElementById('chatInput').addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      sendMessage();
    }
  });
});