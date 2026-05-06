let modelOverview = null;

function joinList(value) {
  return (value || []).join(',');
}

function renderProviders(overview) {
  const box = document.getElementById('providerCards');
  const config = overview.config || {};
  const providers = config.providers || {};
  box.innerHTML = Object.entries(providers).map(([key, item]) => `
    <article class="mini-card" data-provider="${escapeHtml(key)}">
      <h3>${escapeHtml(key)}</h3>
      <div class="chip-row">
        <span class="chip">${escapeHtml(item.provider || '')}</span>
        <span class="chip">${item.enabled ? 'enabled' : 'disabled'}</span>
        <span class="chip">${escapeHtml(item.credential_source || '') || '无凭证来源'}</span>
      </div>
      <div class="grid-3">
        <div class="field"><label>provider</label><input data-key="provider" value="${escapeHtml(item.provider || '')}"></div>
        <div class="field"><label>model</label><input data-key="model" value="${escapeHtml(item.model || '')}"></div>
        <div class="field"><label>base_url</label><input data-key="base_url" value="${escapeHtml(item.base_url || '')}"></div>
      </div>
      <div class="grid-3">
        <div class="field"><label>api_key_env</label><input data-key="api_key_env" value="${escapeHtml(item.api_key_env || '')}"></div>
        <div class="field"><label>api_key_command</label><input data-key="api_key_command" value="${escapeHtml(item.api_key_command || '')}"></div>
        <div class="field"><label>max_tokens_param</label><input data-key="max_tokens_param" value="${escapeHtml(item.max_tokens_param || '')}"></div>
      </div>
      <div class="grid-3">
        <div class="field"><label>temperature</label><input data-key="temperature" type="number" step="0.1" value="${escapeHtml(item.temperature ?? 0)}"></div>
        <div class="field"><label>max_tokens</label><input data-key="max_tokens" type="number" step="1" value="${escapeHtml(item.max_tokens ?? 0)}"></div>
        <div class="field"><label>capability_score</label><input data-key="capability_score" type="number" step="1" value="${escapeHtml(item.capability_score ?? 0)}"></div>
      </div>
      <div class="grid-3">
        <label class="switch"><input data-key="enabled" type="checkbox" ${item.enabled ? 'checked' : ''}> enabled</label>
        <label class="switch"><input data-key="free_tier" type="checkbox" ${item.free_tier ? 'checked' : ''}> free_tier</label>
        <label class="switch"><input data-key="api_key_from_copilot_config" type="checkbox" ${item.api_key_from_copilot_config ? 'checked' : ''}> Copilot 自动发现</label>
      </div>
    </article>
  `).join('');

  const models = config.models || {};
  document.getElementById('rolePlanner').value = joinList(models.planner);
  document.getElementById('roleTester').value = joinList(models.tester);
  document.getElementById('roleValidator').value = joinList(models.validator);
  document.getElementById('roleReporter').value = joinList(models.reporter);
  document.getElementById('roleSkill').value = joinList(models.skill);
}

function collectProviders() {
  const providers = {};
  document.querySelectorAll('[data-provider]').forEach((card) => {
    const key = card.getAttribute('data-provider');
    providers[key] = {};
    card.querySelectorAll('[data-key]').forEach((input) => {
      const field = input.getAttribute('data-key');
      if (input.type === 'checkbox') {
        providers[key][field] = input.checked;
      } else if (['temperature'].includes(field)) {
        providers[key][field] = Number(input.value || 0);
      } else if (['max_tokens', 'capability_score'].includes(field)) {
        providers[key][field] = Number(input.value || 0);
      } else {
        providers[key][field] = input.value;
      }
    });
  });
  return providers;
}

function splitModelList(value) {
  return value.split(',').map((item) => item.trim()).filter(Boolean);
}

async function loadModels() {
  try {
    modelOverview = await fetchJson('/api/overview');
    renderProviders(modelOverview);
    setStatus('modelStatus', '模型配置已加载。', 'ok');
  } catch (error) {
    setStatus('modelStatus', error.message || String(error), 'err');
  }
}

async function saveModels() {
  try {
    const updates = {
      'providers': collectProviders(),
      'models.planner': splitModelList(document.getElementById('rolePlanner').value),
      'models.tester': splitModelList(document.getElementById('roleTester').value),
      'models.validator': splitModelList(document.getElementById('roleValidator').value),
      'models.reporter': splitModelList(document.getElementById('roleReporter').value),
      'models.skill': splitModelList(document.getElementById('roleSkill').value),
    };
    await postAction('config-batch-set', {updates});
    setStatus('modelStatus', '模型配置已保存。', 'ok');
    await loadModels();
  } catch (error) {
    setStatus('modelStatus', error.message || String(error), 'err');
  }
}

async function probeModels() {
  try {
    const result = await postAction('probe-models');
    document.getElementById('probeOutput').textContent = prettyJson(result.models || result);
    setStatus('modelStatus', '模型探测完成。', 'ok');
  } catch (error) {
    setStatus('modelStatus', error.message || String(error), 'err');
  }
}

window.addEventListener('DOMContentLoaded', loadModels);