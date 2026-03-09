let editor;
let latestTheme = null;
let pendingSessionId = null;
let pollTimer = null;

const statusEl = document.getElementById('status');
const previewEl = document.getElementById('theme-preview');
const paletteEl = document.getElementById('palette');
const blockListEl = document.getElementById('block-list');
const captureHintEl = document.getElementById('capture-hint');
const themesListEl = document.getElementById('themes-list');

const QUICK_BLOCKS = [
  { label: 'Heading', content: '<h2 style="margin:0 0 12px;">New section title</h2>' },
  { label: 'Paragraph', content: '<p style="margin:0 0 16px;">Write your message here.</p>' },
  {
    label: 'Image',
    content: '<img src="https://picsum.photos/600/260" alt="Banner" style="display:block;width:100%;height:auto;border:0;" />',
  },
  { label: 'Button', content: '<a href="#" class="button btn-primary" style="display:inline-block;">Call To Action</a>' },
  { label: 'Divider', content: '<hr style="border:0;border-top:1px solid #dbe1ea;margin:18px 0;" />' },
  {
    label: 'Two Columns',
    content: `
      <table width="100%" cellpadding="0" cellspacing="0" border="0">
        <tr>
          <td width="50%" style="padding:8px;vertical-align:top;">
            <h3 style="margin-top:0;">Left</h3>
            <p>Column content.</p>
          </td>
          <td width="50%" style="padding:8px;vertical-align:top;">
            <h3 style="margin-top:0;">Right</h3>
            <p>Column content.</p>
          </td>
        </tr>
      </table>
    `,
  },
];

function setStatus(message, isError = false) {
  statusEl.textContent = message;
  statusEl.style.background = isError ? '#ffe9ea' : '#edf3ff';
  statusEl.style.color = isError ? '#8b1d2c' : '#2f3d57';
}

function setPendingCapture(sessionId, instructions = '') {
  pendingSessionId = sessionId;
  document.getElementById('capture-btn').disabled = !sessionId;
  document.getElementById('cancel-capture-btn').disabled = !sessionId;
  captureHintEl.textContent = sessionId
    ? `Session ${sessionId.slice(0, 8)}... ${instructions}`
    : 'No pending headed session.';
}

function applyScrapeResult(data) {
  latestTheme = data.theme;
  previewEl.textContent = JSON.stringify(
    {
      confidence: data.confidence,
      engine_chain: data.engine_chain,
      evidence: data.evidence,
      theme: data.theme,
    },
    null,
    2
  );
  renderPalette(data.colors || []);

  const warningText = (data.warnings || []).join(' | ');
  const confidenceText = typeof data.confidence === 'number' ? `confidence ${(data.confidence * 100).toFixed(0)}%` : '';
  setStatus(
    warningText
      ? `Theme loaded (${confidenceText}) with warnings: ${warningText}`
      : `Theme loaded (${confidenceText}).`
  );
}

function startStatusPolling() {
  if (!pendingSessionId) return;
  if (pollTimer) {
    clearInterval(pollTimer);
  }

  pollTimer = setInterval(async () => {
    if (!pendingSessionId) {
      clearInterval(pollTimer);
      pollTimer = null;
      return;
    }

    try {
      const response = await fetch(`/api/scrape-session/status?session_id=${encodeURIComponent(pendingSessionId)}`);
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data?.error?.message || 'status check failed');
      }

      if (data.result) {
        setPendingCapture(null);
        applyScrapeResult(data.result);
        clearInterval(pollTimer);
        pollTimer = null;
        return;
      }

      if (data.state === 'awaiting_user') {
        captureHintEl.textContent = `Awaiting user action: ${data.instructions || 'Complete challenge/login then capture.'}`;
      } else if (data.state === 'loading') {
        captureHintEl.textContent = `Loading: ${data.instructions || 'Waiting for stable page...'}`;
      } else if (data.state === 'failed') {
        setStatus(`Headed capture failed: ${data.error || data.reason || 'unknown error'}`, true);
        setPendingCapture(null);
        clearInterval(pollTimer);
        pollTimer = null;
      }
    } catch (error) {
      setStatus(`Status polling failed: ${error.message || 'unknown error'}`, true);
    }
  }, 1200);
}

function settingsPayloadFromForm() {
  return {
    ai_provider: document.getElementById('ai-provider').value,
    cloud_api_key: document.getElementById('cloud-api-key').value,
    cloud_base_url: document.getElementById('cloud-base-url').value,
    cloud_model: document.getElementById('cloud-model').value,
    ollama_base_url: document.getElementById('ollama-base-url').value,
    ollama_model: document.getElementById('ollama-model').value,
  };
}

function applySettingsToForm(settings = {}) {
  document.getElementById('ai-provider').value = settings.ai_provider || 'off';
  document.getElementById('cloud-api-key').value = settings.cloud_api_key || '';
  document.getElementById('cloud-base-url').value = settings.cloud_base_url || 'https://openrouter.ai/api/v1';
  document.getElementById('cloud-model').value = settings.cloud_model || 'openai/gpt-4.1-mini';
  document.getElementById('ollama-base-url').value = settings.ollama_base_url || 'http://127.0.0.1:11434';
  document.getElementById('ollama-model').value = settings.ollama_model || 'llama3.1';
}

async function loadSettings() {
  try {
    const response = await fetch('/api/settings');
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data?.error?.message || 'Failed to load settings');
    }
    applySettingsToForm(data);
  } catch (error) {
    setStatus(`Settings load failed: ${error.message || 'unknown error'}`, true);
  }
}

async function saveSettings() {
  setStatus('Saving settings...');
  try {
    const response = await fetch('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(settingsPayloadFromForm()),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data?.error?.message || 'Failed to save settings');
    }
    applySettingsToForm(data);
    setStatus('Settings saved to .env');
  } catch (error) {
    setStatus(`Settings save failed: ${error.message || 'unknown error'}`, true);
  }
}

function renderQuickBlocks() {
  blockListEl.innerHTML = '';
  QUICK_BLOCKS.forEach((block) => {
    const button = document.createElement('button');
    button.className = 'block-item';
    button.textContent = block.label;
    button.addEventListener('click', () => {
      if (!editor) {
        setStatus('Editor is not ready.', true);
        return;
      }
      editor.addComponents(block.content);
      setStatus(`Added: ${block.label}`);
    });
    blockListEl.appendChild(button);
  });
}

function renderPalette(colors = []) {
  paletteEl.innerHTML = '';
  colors.slice(0, 6).forEach((color) => {
    const swatch = document.createElement('div');
    swatch.className = 'swatch';
    swatch.style.background = color;
    swatch.title = color;
    paletteEl.appendChild(swatch);
  });
}

function applyTheme(theme) {
  if (!editor || !theme) return;

  const rootCss = `
    body { font-family: ${theme.typography.bodyFont}, Arial, sans-serif; color: ${theme.palette.secondary}; }
    h1, h2, h3, h4 { font-family: ${theme.typography.headingFont}, Arial, sans-serif; }
    a.button, .btn-primary {
      background: ${theme.buttonPrimary.background};
      color: ${theme.buttonPrimary.textColor};
      border-radius: ${theme.buttonPrimary.borderRadius};
      border: ${theme.buttonPrimary.border};
      padding: ${theme.buttonPrimary.padding};
      display: inline-block;
      text-decoration: none;
    }
    .btn-secondary {
      background: ${theme.buttonSecondary.background};
      color: ${theme.buttonSecondary.textColor};
      border-radius: ${theme.buttonSecondary.borderRadius};
      border: ${theme.buttonSecondary.border};
      padding: ${theme.buttonSecondary.padding};
      display: inline-block;
      text-decoration: none;
    }
  `;

  editor.setStyle(`${editor.getCss()}\n${rootCss}`);
  document.documentElement.style.setProperty('--primary', theme.palette.primary);
}

async function loadThemes() {
  try {
    const response = await fetch('/api/themes');
    const data = await response.json();
    const themes = Array.isArray(data.themes) ? data.themes : [];

    themesListEl.innerHTML = '';
    themes.forEach((item) => {
      const row = document.createElement('div');
      row.className = 'theme-item';
      row.innerHTML = `<strong>${item.name}</strong>`;

      const applyBtn = document.createElement('button');
      applyBtn.className = 'btn ghost tiny';
      applyBtn.textContent = 'Apply';
      applyBtn.addEventListener('click', async () => {
        const res = await fetch('/api/themes/apply', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id: item.id }),
        });
        const payload = await res.json();
        if (!res.ok) {
          setStatus(payload?.error?.message || 'Failed to apply theme.', true);
          return;
        }
        latestTheme = payload.theme;
        renderPalette(payload.theme?.palette?.all || []);
        previewEl.textContent = JSON.stringify(payload.theme, null, 2);
        setStatus(`Applied saved theme: ${payload.name}`);
      });

      const renameBtn = document.createElement('button');
      renameBtn.className = 'btn ghost tiny';
      renameBtn.textContent = 'Rename';
      renameBtn.addEventListener('click', async () => {
        const name = window.prompt('New theme name:', item.name);
        if (!name) return;
        await fetch('/api/themes/rename', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id: item.id, name }),
        });
        loadThemes();
      });

      const deleteBtn = document.createElement('button');
      deleteBtn.className = 'btn ghost tiny';
      deleteBtn.textContent = 'Delete';
      deleteBtn.addEventListener('click', async () => {
        await fetch('/api/themes/delete', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id: item.id }),
        });
        loadThemes();
      });

      const actions = document.createElement('div');
      actions.className = 'theme-item-actions';
      actions.appendChild(applyBtn);
      actions.appendChild(renameBtn);
      actions.appendChild(deleteBtn);

      row.appendChild(actions);
      themesListEl.appendChild(row);
    });
  } catch (error) {
    setStatus(`Failed to load themes: ${error.message || 'unknown error'}`, true);
  }
}

async function saveCurrentThemeToLibrary() {
  if (!latestTheme) {
    setStatus('No theme available yet. Scrape first.', true);
    return;
  }

  const name = document.getElementById('theme-name-input').value.trim() || 'Untitled Theme';
  const payload = {
    name,
    theme: latestTheme,
    metadata: {
      source_url: latestTheme?.sourceMeta?.url || '',
      confidence: latestTheme?.sourceMeta?.confidence || null,
      engine: latestTheme?.sourceMeta?.engine || 'unknown',
    },
  };

  try {
    const response = await fetch('/api/themes', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data?.error?.message || 'Failed to save theme');
    }
    setStatus(`Saved theme: ${data.name}`);
    loadThemes();
  } catch (error) {
    setStatus(error.message || 'Failed to save theme.', true);
  }
}

async function scrapeStyles() {
  const url = document.getElementById('url-input').value.trim();
  if (!url) {
    setStatus('Enter a valid URL first.', true);
    return;
  }

  setStatus('Starting headed scrape...');

  try {
    const response = await fetch('/api/scrape-styles', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url }),
    });

    const data = await response.json();
    if (!response.ok) {
      throw new Error(data?.error?.message || 'Failed to scrape styles');
    }

    if (data.needs_interaction) {
      setPendingCapture(data.session_id, data.instructions || data.next_action || 'Browser opened.');
      setStatus('Chromium opened. Waiting for auto-capture or your manual completion.');
      startStatusPolling();
      return;
    }

    setPendingCapture(null);
    applyScrapeResult(data);
  } catch (error) {
    setStatus(error.message || 'Unexpected scrape failure.', true);
  }
}

async function completeHeadedCapture() {
  if (!pendingSessionId) {
    setStatus('No active headed session.', true);
    return;
  }

  setStatus('Capturing styles from headed session...');
  try {
    const response = await fetch('/api/scrape-session/capture', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: pendingSessionId }),
    });

    const data = await response.json();
    if (!response.ok) {
      throw new Error(data?.error?.message || 'Headed capture failed');
    }

    setPendingCapture(null);
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
    applyScrapeResult(data);
  } catch (error) {
    setStatus(error.message || 'Headed capture failed.', true);
  }
}

async function cancelHeadedCapture() {
  if (!pendingSessionId) return;
  try {
    await fetch('/api/scrape-session/cancel', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: pendingSessionId }),
    });
  } catch (_err) {
    // no-op
  }
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
  setPendingCapture(null);
  setStatus('Headed capture cancelled.');
}

async function applyPromptEdit() {
  if (!editor) {
    setStatus('Editor not ready.', true);
    return;
  }

  const prompt = document.getElementById('prompt-input').value.trim();
  if (!prompt) {
    setStatus('Enter a prompt first.', true);
    return;
  }

  setStatus('Applying prompt edit...');

  try {
    const response = await fetch('/api/prompt-edit-email', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        html: editor.getHtml(),
        css: editor.getCss(),
        theme: latestTheme || {},
        prompt,
      }),
    });

    const data = await response.json();
    if (!response.ok) {
      throw new Error(data?.error?.message || 'Prompt edit failed');
    }

    editor.setComponents(data.preview_html || editor.getHtml());
    editor.setStyle(data.preview_css || editor.getCss());

    const operationsCount = Array.isArray(data.operations) ? data.operations.length : 0;
    setStatus(`Prompt applied via ${data.provider || 'deterministic'} (${operationsCount} operations).`);
  } catch (error) {
    setStatus(error.message || 'Prompt edit failed.', true);
  }
}

async function exportEmail() {
  if (!editor) return;

  setStatus('Exporting inlined HTML...');

  try {
    const payload = {
      html: editor.getHtml(),
      css: editor.getCss(),
      options: { tableSafe: true },
    };

    const response = await fetch('/api/export-email-save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });

    const data = await response.json();
    if (!response.ok) {
      throw new Error(data?.error?.message || 'Export failed');
    }

    setStatus(`Export complete. Saved: ${data.path || 'Downloads folder'}`);
  } catch (error) {
    setStatus(error.message || 'Export failed.', true);
  }
}

function initBuilder() {
  if (!window.grapesjs) {
    setStatus('GrapesJS failed to load. Verify bundled assets or network access.', true);
    return;
  }

  editor = grapesjs.init({
    container: '#gjs',
    height: '100%',
    storageManager: false,
    fromElement: false,
    plugins: ['gjs-preset-newsletter'],
    pluginsOpts: {
      'gjs-preset-newsletter': {},
    },
  });

  editor.setComponents(`
    <table width="100%" cellpadding="0" cellspacing="0" border="0">
      <tr>
        <td align="center">
          <h1>Launch Update</h1>
          <p>Drag blocks from the left panel and edit this content.</p>
          <a class="button btn-primary" href="#">Primary CTA</a>
        </td>
      </tr>
    </table>
  `);
}

window.addEventListener('DOMContentLoaded', () => {
  initBuilder();
  renderQuickBlocks();
  setPendingCapture(null);
  loadSettings();
  loadThemes();

  document.getElementById('scrape-btn').addEventListener('click', scrapeStyles);
  document.getElementById('apply-btn').addEventListener('click', () => {
    if (!latestTheme) {
      setStatus('Scrape a URL first to apply theme.', true);
      return;
    }
    applyTheme(latestTheme);
    setStatus('Theme applied to editor styles.');
  });
  document.getElementById('capture-btn').addEventListener('click', completeHeadedCapture);
  document.getElementById('cancel-capture-btn').addEventListener('click', cancelHeadedCapture);
  document.getElementById('save-theme-btn').addEventListener('click', saveCurrentThemeToLibrary);
  document.getElementById('prompt-btn').addEventListener('click', applyPromptEdit);
  document.getElementById('export-btn').addEventListener('click', exportEmail);
  document.getElementById('save-settings-btn').addEventListener('click', saveSettings);
});
