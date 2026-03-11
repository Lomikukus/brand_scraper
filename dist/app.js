let editor;
let latestTheme = null;
let pendingSessionId = null;
let pollTimer = null;
let pollRetryCount = 0;
let progressDepth = 0;
let latestLogoCandidates = [];

const statusEl = document.getElementById('status');
const providerStatusEl = document.getElementById('provider-status');
const previewEl = document.getElementById('theme-preview');
const paletteEl = document.getElementById('palette');
const blockListEl = document.getElementById('block-list');
const captureHintEl = document.getElementById('capture-hint');
const themesListEl = document.getElementById('themes-list');
const logoSelectEl = document.getElementById('logo-select');
const logoPreviewEl = document.getElementById('logo-preview');
const progressOverlayEl = document.getElementById('progress-overlay');
const progressTitleEl = document.getElementById('progress-title');
const progressStepEl = document.getElementById('progress-step');

const THEME_BLOCK_START = '/*__ACTIVE_THEME_START__*/';
const THEME_BLOCK_END = '/*__ACTIVE_THEME_END__*/';
const LOGO_BLOCK_MARKER = 'data-company-logo-block';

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

function setProviderStatus(configured = 'off', used = 'off', warnings = []) {
  const warningText = Array.isArray(warnings) && warnings.length > 0 ? ` | ${warnings[0]}` : '';
  providerStatusEl.textContent = `AI: configured ${configured}, used ${used}${warningText}`;
  providerStatusEl.style.background = configured === used ? '#e7f7ee' : '#fff4d8';
  providerStatusEl.style.color = configured === used ? '#155e3c' : '#8a5a00';
}

function showProgress(title = 'Working...', step = 'Please wait...') {
  if (!progressOverlayEl) return;
  progressTitleEl.textContent = title;
  progressStepEl.textContent = step;
  progressOverlayEl.classList.add('visible');
}

function updateProgress(title, step) {
  if (!progressOverlayEl) return;
  if (title) progressTitleEl.textContent = title;
  if (step) progressStepEl.textContent = step;
}

function hideProgress() {
  if (!progressOverlayEl) return;
  progressOverlayEl.classList.remove('visible');
}

async function runWithProgress(title, step, action) {
  progressDepth += 1;
  showProgress(title, step);
  try {
    return await action();
  } finally {
    progressDepth = Math.max(0, progressDepth - 1);
    if (progressDepth === 0) {
      hideProgress();
    }
  }
}

async function runWithButtonFeedback(buttonEl, loadingText, successText, action, options = {}) {
  if (!buttonEl) {
    return action();
  }
  const { restoreOnSuccess = true, restoreOnError = true, successDurationMs = 850 } = options;
  const originalText = buttonEl.textContent;
  buttonEl.disabled = true;
  buttonEl.classList.remove('is-success');
  buttonEl.classList.add('is-loading');
  if (loadingText) {
    buttonEl.textContent = loadingText;
  }

  try {
    const result = await action();
    buttonEl.classList.remove('is-loading');
    buttonEl.classList.add('is-success');
    if (successText) {
      buttonEl.textContent = successText;
    }
    window.setTimeout(() => {
      buttonEl.classList.remove('is-success');
      buttonEl.textContent = originalText;
      if (restoreOnSuccess) {
        buttonEl.disabled = false;
      }
    }, successDurationMs);
    return result;
  } catch (error) {
    buttonEl.classList.remove('is-loading');
    if (restoreOnError) {
      buttonEl.disabled = false;
    }
    buttonEl.textContent = originalText;
    throw error;
  }
}

function setPendingCapture(sessionId, instructions = '') {
  pendingSessionId = sessionId;
  document.getElementById('capture-btn').disabled = true;
  document.getElementById('cancel-capture-btn').disabled = !sessionId;
  document.getElementById('scrape-btn').disabled = !!sessionId;
  captureHintEl.textContent = sessionId
    ? `Session ${sessionId.slice(0, 8)}... ${instructions}`
    : 'No pending headed session.';
}

function stripManagedThemeCss(css) {
  if (!css) return '';
  const pattern = new RegExp(`${THEME_BLOCK_START}[\\s\\S]*?${THEME_BLOCK_END}`, 'g');
  return css.replace(pattern, '').trim();
}

function ensureCenteredButtonRules(cssText) {
  if (cssText.includes('text-align: center !important')) {
    return cssText;
  }
  return `${cssText}\n.button, a.button, .btn, .btn-primary, .btn-secondary, .gjs-btn, .gjs-btn span, td .button, .button td, .button span, [role='button'], button { text-align: center !important; }`;
}

function escapeCssString(value) {
  return String(value || '').replaceAll('\\', '\\\\').replaceAll('"', '\\"');
}

function buildButtonIconCss(button, selector) {
  const iconChar = String(button?.iconChar || '').trim();
  const iconSvgDataUri = String(button?.iconSvgDataUri || '').trim();
  const iconImage = String(button?.iconImage || '').trim();
  const iconPlacement = String(button?.iconPlacement || 'right').toLowerCase() === 'left' ? 'left' : 'right';
  const iconUrl = iconSvgDataUri || iconImage;

  if (!iconChar && !iconUrl) {
    return '';
  }

  const pseudo = iconPlacement === 'left' ? '::before' : '::after';
  const margin = iconPlacement === 'left' ? '0 8px 0 0' : '0 0 0 8px';

  if (iconUrl) {
    return `
      ${selector}${pseudo} {
        content: "";
        display: inline-block;
        width: 1em;
        height: 1em;
        margin: ${margin};
        vertical-align: middle;
        background-image: url("${escapeCssString(iconUrl)}");
        background-repeat: no-repeat;
        background-position: center;
        background-size: contain;
      }
    `;
  }

  return `
    ${selector}${pseudo} {
      content: "${escapeCssString(iconChar)}";
      display: inline-block;
      margin: ${margin};
      vertical-align: middle;
      line-height: 1;
      font-weight: 700;
    }
  `;
}

function buildThemeCss(theme) {
  const bodyFont = theme?.typography?.bodyFont || 'Arial';
  const headingFont = theme?.typography?.headingFont || bodyFont;
  const secondary = theme?.palette?.secondary || '#111111';
  const primary = theme?.buttonPrimary || {};
  const secondaryBtn = theme?.buttonSecondary || {};
  const primaryIconCss = buildButtonIconCss(primary, 'a.button.btn-primary, .btn-primary, .gjs-btn.btn-primary');
  const secondaryIconCss = buildButtonIconCss(secondaryBtn, 'a.button.btn-secondary, .btn-secondary, .gjs-btn.btn-secondary');

  const css = `
    body { font-family: ${bodyFont}, Arial, sans-serif; color: ${secondary}; }
    h1, h2, h3, h4 { font-family: ${headingFont}, Arial, sans-serif; }
    a.button, .btn-primary, .btn, .gjs-btn {
      background: ${primary.background || '#0A84FF'};
      color: ${primary.textColor || '#FFFFFF'};
      border-radius: ${primary.borderRadius || '6px'};
      border: ${primary.border || 'none'};
      padding: ${primary.padding || '12px 20px'};
      display: inline-block;
      text-decoration: none;
      text-align: center !important;
    }
    .btn-secondary {
      background: ${secondaryBtn.background || 'transparent'};
      color: ${secondaryBtn.textColor || '#0A84FF'};
      border-radius: ${secondaryBtn.borderRadius || '6px'};
      border: ${secondaryBtn.border || '1px solid #0A84FF'};
      padding: ${secondaryBtn.padding || '12px 20px'};
      display: inline-block;
      text-decoration: none;
      text-align: center !important;
    }
    .button td, .button span, td .button, .gjs-btn span, button, [role='button'] { text-align: center !important; }
    ${primaryIconCss}
    ${secondaryIconCss}
  `;
  return ensureCenteredButtonRules(css);
}

function upsertThemeCss(themeCss) {
  if (!editor) return;
  const baseCss = stripManagedThemeCss(editor.getCss());
  const finalCss = ensureCenteredButtonRules(themeCss);
  editor.setStyle(`${baseCss}\n${THEME_BLOCK_START}\n${finalCss}\n${THEME_BLOCK_END}`);
}

function escapeAttr(value) {
  return String(value || '')
    .replaceAll('&', '&amp;')
    .replaceAll('"', '&quot;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;');
}

function upsertLogoFooter(theme) {
  if (!editor) return;

  const logoUrl = theme?.sourceMeta?.logoUrl;
  const html = editor.getHtml() || '';
  const parser = new DOMParser();
  const doc = parser.parseFromString(html, 'text/html');
  let block = doc.querySelector(`[${LOGO_BLOCK_MARKER}]`);

  if (!logoUrl) {
    if (block) {
      block.remove();
      editor.setComponents(doc.body.innerHTML);
    }
    return;
  }

  const safeLogo = escapeAttr(logoUrl);
  const logoMarkup = `
    <tr>
      <td align="center" style="padding-top:16px; text-align:center;">
        <img src="${safeLogo}" alt="Company Logo" style="display:block;max-width:160px;width:100%;height:auto;margin:0 auto;" />
      </td>
    </tr>
  `;

  if (!block) {
    block = doc.createElement('table');
    block.setAttribute(LOGO_BLOCK_MARKER, 'true');
    block.setAttribute('width', '100%');
    block.setAttribute('cellpadding', '0');
    block.setAttribute('cellspacing', '0');
    block.setAttribute('border', '0');
    block.innerHTML = logoMarkup;
    doc.body.appendChild(block);
  } else {
    block.innerHTML = logoMarkup;
  }

  editor.setComponents(doc.body.innerHTML);
}

function applyTheme(theme) {
  if (!editor || !theme) return;
  const rootCss = buildThemeCss(theme);
  upsertThemeCss(rootCss);
  upsertLogoFooter(theme);
  document.documentElement.style.setProperty('--primary', theme?.palette?.primary || '#0A84FF');
}

function clampForPreview(value, depth = 0) {
  if (depth > 3) return '[trimmed]';
  if (Array.isArray(value)) {
    return value.slice(0, 8).map((x) => clampForPreview(x, depth + 1));
  }
  if (value && typeof value === 'object') {
    const out = {};
    const keys = Object.keys(value).slice(0, 18);
    keys.forEach((k) => {
      out[k] = clampForPreview(value[k], depth + 1);
    });
    return out;
  }
  if (typeof value === 'string' && value.length > 180) {
    return `${value.slice(0, 177)}...`;
  }
  return value;
}

function renderLogoCandidates(candidates, selectedUrl) {
  latestLogoCandidates = Array.isArray(candidates) ? candidates : [];
  logoSelectEl.innerHTML = '';

  if (!latestLogoCandidates.length) {
    const opt = document.createElement('option');
    opt.value = '';
    opt.textContent = 'No logo detected';
    logoSelectEl.appendChild(opt);
    logoPreviewEl.style.display = 'none';
    return;
  }

  latestLogoCandidates.forEach((candidate, idx) => {
    const opt = document.createElement('option');
    opt.value = candidate.url || '';
    const score = typeof candidate.score === 'number' ? ` (${Math.round(candidate.score * 100)}%)` : '';
    opt.textContent = `${idx + 1}. ${candidate.source || 'candidate'}${score}`;
    logoSelectEl.appendChild(opt);
  });

  const preferred = selectedUrl || latestLogoCandidates[0]?.url || '';
  logoSelectEl.value = preferred;
  if (!logoSelectEl.value && logoSelectEl.options.length) {
    logoSelectEl.selectedIndex = 0;
  }

  const current = logoSelectEl.value;
  logoPreviewEl.style.display = current ? 'block' : 'none';
  logoPreviewEl.src = current || '';
}

function applyScrapeResult(data) {
  latestTheme = data.theme;
  if (latestTheme?.sourceMeta) {
    latestTheme.sourceMeta.logoUrl = data.selected_logo_url || latestTheme.sourceMeta.logoUrl || null;
  }
  applyTheme(latestTheme);

  renderLogoCandidates(data.logo_candidates || data.evidence?.logos || [], data.selected_logo_url || data.logo_url || null);

  setProviderStatus(data.provider_configured || 'off', data.provider_used || 'off', data.provider_warnings || []);

  previewEl.textContent = JSON.stringify(
    clampForPreview({
      confidence: data.confidence,
      engine_chain: data.engine_chain,
      provider: {
        configured: data.provider_configured,
        used: data.provider_used,
        warnings: data.provider_warnings,
      },
      session_meta: data.session_meta,
      evidence: data.evidence,
      selected_logo_url: data.selected_logo_url || data?.theme?.sourceMeta?.logoUrl || null,
      theme: data.theme,
    }),
    null,
    2
  );
  renderPalette(data.colors || data?.theme?.palette?.all || []);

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
    window.clearTimeout(pollTimer);
    pollTimer = null;
  }
  pollRetryCount = 0;

  const scheduleNext = (delayMs) => {
    pollTimer = window.setTimeout(pollOnce, delayMs);
  };

  const phaseText = (phase, attempts, maxAttempts) => {
    if (phase === 'opening_browser') return 'Opening Chromium';
    if (phase === 'cookie_handling') return 'Accepting cookie banner';
    if (phase === 'auto_capture') return `Auto-capture in progress (${attempts}/${maxAttempts})`;
    if (phase === 'ai_refine') return 'Refining theme with AI';
    if (phase === 'applying_theme') return 'Applying theme to editor';
    return `Auto-capture in progress (${attempts}/${maxAttempts})`;
  };

  const pollOnce = async () => {
    if (!pendingSessionId) {
      if (pollTimer) {
        window.clearTimeout(pollTimer);
        pollTimer = null;
      }
      return;
    }

    try {
      const response = await fetch(`/api/scrape-session/status?session_id=${encodeURIComponent(pendingSessionId)}`);
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data?.error?.message || 'status check failed');
      }

      pollRetryCount = 0;
      const meta = data.session_meta || data?.result?.session_meta || {};
      const attempts = meta.auto_capture_attempts || 0;
      const maxAttempts = meta.max_auto_capture_attempts || 5;
      const phase = meta.phase || 'auto_capture';
      updateProgress('Scraping Website', phaseText(phase, attempts, maxAttempts));

      if (data.result) {
        setPendingCapture(null);
        applyScrapeResult({ ...data.result, session_meta: meta });
        if (pollTimer) {
          window.clearTimeout(pollTimer);
          pollTimer = null;
        }
        if (progressDepth === 0) hideProgress();
        return;
      }

      if (data.state === 'awaiting_user') {
        document.getElementById('capture-btn').disabled = false;
        captureHintEl.textContent = `Awaiting user action (${attempts}/${maxAttempts} attempts): ${data.instructions || 'Complete challenge/login then capture.'}`;
      } else if (data.state === 'loading') {
        document.getElementById('capture-btn').disabled = true;
        const cookieNote = meta.cookie_clicked_count > 0 ? ` (cookie accepted ${meta.cookie_clicked_count}x)` : '';
        captureHintEl.textContent = `Loading: ${data.instructions || 'Waiting for stable page...'}${cookieNote}`;
      } else if (data.state === 'failed' || data.state === 'cancelled') {
        setStatus(`Headed capture ${data.state}: ${data.error || data.reason || 'unknown error'}`, true);
        setPendingCapture(null);
        if (pollTimer) {
          window.clearTimeout(pollTimer);
          pollTimer = null;
        }
        if (progressDepth === 0) hideProgress();
        return;
      }

      scheduleNext(1000);
    } catch (error) {
      pollRetryCount += 1;
      const retryDelay = Math.min(4000, 1000 * (2 ** Math.min(2, pollRetryCount - 1)));
      setStatus(`Connection issue while polling (${pollRetryCount}). Still working...`);
      updateProgress('Scraping Website', `Reconnecting in ${Math.ceil(retryDelay / 1000)}s`);
      scheduleNext(retryDelay);
    }
  };

  scheduleNext(350);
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
  setProviderStatus(settings.ai_provider || 'off', 'off', []);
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

async function saveSettings(buttonEl) {
  setStatus('Saving settings...');
  try {
    await runWithButtonFeedback(buttonEl, 'Saving...', 'Saved', async () => {
      await runWithProgress('Saving Settings', 'Writing .env values', async () => {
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
      });
    });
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
        try {
          await runWithButtonFeedback(applyBtn, 'Applying...', 'Applied', async () => {
            await runWithProgress('Applying Theme', 'Loading saved theme', async () => {
              const res = await fetch('/api/themes/apply', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ id: item.id }),
              });
              const payload = await res.json();
              if (!res.ok) {
                throw new Error(payload?.error?.message || 'Failed to apply theme.');
              }
              latestTheme = payload.theme;
              applyTheme(latestTheme);
              renderPalette(payload.theme?.palette?.all || []);
              renderLogoCandidates(
                latestTheme?.sourceMeta?.logoUrl
                  ? [{ url: latestTheme.sourceMeta.logoUrl, source: 'saved_theme', score: 1.0 }]
                  : [],
                latestTheme?.sourceMeta?.logoUrl || null
              );
              previewEl.textContent = JSON.stringify(clampForPreview(payload.theme), null, 2);
              setStatus(`Applied saved theme: ${payload.name}`);
            });
          });
        } catch (error) {
          setStatus(error.message || 'Failed to apply theme.', true);
        }
      });

      const renameBtn = document.createElement('button');
      renameBtn.className = 'btn ghost tiny';
      renameBtn.textContent = 'Rename';
      renameBtn.addEventListener('click', async () => {
        const name = window.prompt('New theme name:', item.name);
        if (!name) return;
        await runWithButtonFeedback(renameBtn, 'Renaming...', 'Renamed', async () => {
          await runWithProgress('Updating Theme', 'Renaming preset', async () => {
            await fetch('/api/themes/rename', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ id: item.id, name }),
            });
            await loadThemes();
          });
        });
      });

      const deleteBtn = document.createElement('button');
      deleteBtn.className = 'btn ghost tiny';
      deleteBtn.textContent = 'Delete';
      deleteBtn.addEventListener('click', async () => {
        await runWithButtonFeedback(deleteBtn, 'Deleting...', 'Deleted', async () => {
          await runWithProgress('Updating Theme', 'Deleting preset', async () => {
            await fetch('/api/themes/delete', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ id: item.id }),
            });
            await loadThemes();
          });
        });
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

async function saveCurrentThemeToLibrary(buttonEl) {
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
      logo_url: latestTheme?.sourceMeta?.logoUrl || null,
    },
  };

  try {
    await runWithButtonFeedback(buttonEl, 'Saving...', 'Saved', async () => {
      await runWithProgress('Saving Theme', 'Writing to local theme library', async () => {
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
        await loadThemes();
      });
    });
  } catch (error) {
    setStatus(error.message || 'Failed to save theme.', true);
  }
}

async function scrapeStyles(buttonEl) {
  const url = document.getElementById('url-input').value.trim();
  if (!url) {
    setStatus('Enter a valid URL first.', true);
    return;
  }

  setStatus('Starting headed scrape...');
  showProgress('Scraping Website', 'Opening Chromium');

  try {
    await runWithButtonFeedback(buttonEl, 'Starting...', 'Started', async () => {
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
        updateProgress('Scraping Website', 'Auto-capture in progress');
        setStatus('Chromium opened. Waiting for auto-capture or your manual completion.');
        startStatusPolling();
        return;
      }

      setPendingCapture(null);
      applyScrapeResult(data);
      hideProgress();
    }, { restoreOnSuccess: false });
  } catch (error) {
    if (!pendingSessionId && buttonEl) {
      buttonEl.disabled = false;
    }
    setStatus(error.message || 'Unexpected scrape failure.', true);
    hideProgress();
  }
}

async function completeHeadedCapture(buttonEl) {
  if (!pendingSessionId) {
    setStatus('No active headed session.', true);
    return;
  }

  setStatus('Capturing styles from headed session...');
  try {
    if (pollTimer) {
      window.clearTimeout(pollTimer);
      pollTimer = null;
    }
    await runWithButtonFeedback(buttonEl, 'Capturing...', 'Captured', async () => {
      await runWithProgress('Scraping Website', 'Manual capture in progress', async () => {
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
        applyScrapeResult(data);
      });
    }, { restoreOnSuccess: false });
  } catch (error) {
    setStatus(error.message || 'Headed capture failed.', true);
    if (pendingSessionId) {
      startStatusPolling();
    }
  }
}

async function cancelHeadedCapture(buttonEl) {
  if (!pendingSessionId) return;
  try {
    await runWithButtonFeedback(buttonEl, 'Cancelling...', 'Cancelled', async () => {
      await runWithProgress('Cancelling', 'Closing headed scrape session', async () => {
        await fetch('/api/scrape-session/cancel', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ session_id: pendingSessionId }),
        });
      });
    }, { restoreOnSuccess: false });
  } catch (_err) {
    // no-op
  }
  if (pollTimer) {
    window.clearTimeout(pollTimer);
    pollTimer = null;
  }
  setPendingCapture(null);
  setStatus('Headed capture cancelled.');
}

async function applyPromptEdit(buttonEl) {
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
    await runWithButtonFeedback(buttonEl, 'Applying...', 'Applied', async () => {
      await runWithProgress('Applying Prompt', 'Generating structured edits', async () => {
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
        if (latestTheme) {
          applyTheme(latestTheme);
        }

        setProviderStatus(data.provider_configured || 'off', data.provider_used || data.provider || 'off', data.provider_warnings || data.warnings || []);

        const operationsCount = Array.isArray(data.operations) ? data.operations.length : 0;
        setStatus(`Prompt applied via ${data.provider_used || data.provider || 'deterministic'} (${operationsCount} operations).`);
      });
    });
  } catch (error) {
    setStatus(error.message || 'Prompt edit failed.', true);
  }
}

async function exportEmail(buttonEl) {
  if (!editor) return;

  setStatus('Exporting inlined HTML...');

  try {
    await runWithButtonFeedback(buttonEl, 'Exporting...', 'Exported', async () => {
      await runWithProgress('Exporting', 'Inlining CSS and saving HTML', async () => {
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
      });
    });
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
  renderLogoCandidates([], null);

  logoSelectEl.addEventListener('change', () => {
    const selected = logoSelectEl.value || null;
    logoPreviewEl.style.display = selected ? 'block' : 'none';
    logoPreviewEl.src = selected || '';
    if (latestTheme?.sourceMeta) {
      latestTheme.sourceMeta.logoUrl = selected;
      applyTheme(latestTheme);
      setStatus('Logo selection updated.');
    }
  });

  document.getElementById('scrape-btn').addEventListener('click', (event) => scrapeStyles(event.currentTarget));
  document.getElementById('apply-btn').addEventListener('click', () => {
    if (!latestTheme) {
      setStatus('Scrape a URL first to apply theme.', true);
      return;
    }
    applyTheme(latestTheme);
    setStatus('Theme applied to editor styles.');
  });
  document.getElementById('capture-btn').addEventListener('click', (event) => completeHeadedCapture(event.currentTarget));
  document.getElementById('cancel-capture-btn').addEventListener('click', (event) => cancelHeadedCapture(event.currentTarget));
  document.getElementById('save-theme-btn').addEventListener('click', (event) => saveCurrentThemeToLibrary(event.currentTarget));
  document.getElementById('prompt-btn').addEventListener('click', (event) => applyPromptEdit(event.currentTarget));
  document.getElementById('export-btn').addEventListener('click', (event) => exportEmail(event.currentTarget));
  document.getElementById('save-settings-btn').addEventListener('click', (event) => saveSettings(event.currentTarget));
});
