let settingsOverview = null;

function renderToggles(overview) {
  const skillsBox = document.getElementById('skillsToggles');
  const targetsBox = document.getElementById('targetToggles');
  const config = overview.config || {};
  const skillEntries = config.skills?.entries || {};
  const targetEntries = config.targets?.entries || {};

  skillsBox.innerHTML = Object.entries(skillEntries).map(([name, item]) => `
    <label class="toggle-row"><span>${escapeHtml(name)}</span><input data-skill="${escapeHtml(name)}" type="checkbox" ${item.enabled ? 'checked' : ''}></label>
  `).join('');

  targetsBox.innerHTML = Object.entries(targetEntries).map(([name, item]) => `
    <label class="toggle-row"><span>${escapeHtml(name)} (${escapeHtml(item.type || 'local')})</span><input data-target="${escapeHtml(name)}" type="checkbox" ${item.enabled ? 'checked' : ''}></label>
  `).join('');
}

function fillEditors(overview) {
  const config = overview.config || {};
  fillJsonTextarea('agentJson', config.agent || {});
  fillJsonTextarea('executionJson', config.execution || {});
  fillJsonTextarea('routingJson', config.routing || {});
  fillJsonTextarea('pluginsJson', config.plugins?.entries || {});
  fillJsonTextarea('skillsJson', config.skills?.entries || {});
  fillJsonTextarea('targetsJson', config.targets?.entries || {});
  fillJsonTextarea('rawConfig', config);
}

async function loadSettingsPage() {
  try {
    settingsOverview = await fetchJson('/api/overview');
    renderToggles(settingsOverview);
    fillEditors(settingsOverview);
    setStatus('settingsStatus', '系统配置已加载。', 'ok');
  } catch (error) {
    setStatus('settingsStatus', error.message || String(error), 'err');
  }
}

async function saveSettings() {
  try {
    const skillEntries = readJsonTextarea('skillsJson');
    document.querySelectorAll('[data-skill]').forEach((input) => {
      const name = input.getAttribute('data-skill');
      skillEntries[name] = {...(skillEntries[name] || {}), enabled: input.checked};
    });
    const targetEntries = readJsonTextarea('targetsJson');
    document.querySelectorAll('[data-target]').forEach((input) => {
      const name = input.getAttribute('data-target');
      targetEntries[name] = {...(targetEntries[name] || {}), enabled: input.checked};
    });
    const updates = {
      'agent': readJsonTextarea('agentJson'),
      'execution': readJsonTextarea('executionJson'),
      'routing': readJsonTextarea('routingJson'),
      'plugins.entries': readJsonTextarea('pluginsJson'),
      'skills.entries': skillEntries,
      'targets.entries': targetEntries,
    };
    const result = await postAction('config-batch-set', {updates});
    fillJsonTextarea('rawConfig', result.config || {});
    setStatus('settingsStatus', '系统配置已保存。', 'ok');
    await loadSettingsPage();
  } catch (error) {
    setStatus('settingsStatus', error.message || String(error), 'err');
  }
}

window.addEventListener('DOMContentLoaded', loadSettingsPage);