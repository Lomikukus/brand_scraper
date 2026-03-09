let editor;
let latestTheme = null;

const statusEl = document.getElementById('status');
const previewEl = document.getElementById('theme-preview');
const paletteEl = document.getElementById('palette');
const blockListEl = document.getElementById('block-list');

const QUICK_BLOCKS = [
  {
    label: 'Heading',
    content: '<h2 style="margin:0 0 12px;">New section title</h2>',
  },
  {
    label: 'Paragraph',
    content: '<p style="margin:0 0 16px;">Write your message here.</p>',
  },
  {
    label: 'Image',
    content: '<img src="https://picsum.photos/600/260" alt="Banner" style="display:block;width:100%;height:auto;border:0;" />',
  },
  {
    label: 'Button',
    content: '<a href="#" class="button btn-primary" style="display:inline-block;">Call To Action</a>',
  },
  {
    label: 'Divider',
    content: '<hr style="border:0;border-top:1px solid #dbe1ea;margin:18px 0;" />',
  },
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

function callDesktopAction(actionName) {
  if (window.pywebview && window.pywebview.api && typeof window.pywebview.api[actionName] === 'function') {
    window.pywebview.api[actionName]();
    return;
  }
  setStatus('Desktop window controls are available only in the app shell.', true);
}

function bindDesktopControls() {
  const closeBtn = document.getElementById('window-close-btn');
  const resizeBtn = document.getElementById('window-resize-btn');
  const fullscreenBtn = document.getElementById('window-fullscreen-btn');

  closeBtn.addEventListener('click', () => callDesktopAction('close_window'));
  resizeBtn.addEventListener('click', () => callDesktopAction('toggle_maximized'));
  fullscreenBtn.addEventListener('click', () => callDesktopAction('toggle_fullscreen'));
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

async function scrapeStyles() {
  const url = document.getElementById('url-input').value.trim();
  if (!url) {
    setStatus('Enter a valid URL first.', true);
    return;
  }

  setStatus('Scraping styles...');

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

    latestTheme = data.theme;
    previewEl.textContent = JSON.stringify(data.theme, null, 2);
    renderPalette(data.colors || []);

    const warningText = (data.warnings || []).join(' | ');
    setStatus(warningText ? `Theme loaded with warnings: ${warningText}` : 'Theme loaded.');
  } catch (error) {
    setStatus(error.message || 'Unexpected scrape failure.', true);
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

    const response = await fetch('/api/export-email', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });

    const data = await response.json();
    if (!response.ok) {
      throw new Error(data?.error?.message || 'Export failed');
    }

    const blob = new Blob([data.inlined_html], { type: 'text/html;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = data.filename || 'email-export.html';
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);

    setStatus('Export complete. File downloaded.');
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
  bindDesktopControls();
  initBuilder();
  renderQuickBlocks();
  document.getElementById('scrape-btn').addEventListener('click', scrapeStyles);
  document.getElementById('apply-btn').addEventListener('click', () => {
    if (!latestTheme) {
      setStatus('Scrape a URL first to apply theme.', true);
      return;
    }
    applyTheme(latestTheme);
    setStatus('Theme applied to editor styles.');
  });
  document.getElementById('export-btn').addEventListener('click', exportEmail);
});
