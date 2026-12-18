const MAX_HTML_BYTES = 24576
const DOC_TAG = /<!doctype\b|<\/?(?:html|head|body)\b/i

export function htmlBytes(html: string): number {
  if (typeof TextEncoder !== 'undefined') return new TextEncoder().encode(html).length
  return new Blob([html]).size
}

export function isGeneratedHtmlValid(html: unknown): html is string {
  return typeof html === 'string' && html.trim().length > 0
    && htmlBytes(html) <= MAX_HTML_BYTES && !DOC_TAG.test(html)
}

export function clampVisualHeight(value: number): number {
  if (!Number.isFinite(value)) return 360
  return Math.min(720, Math.max(180, Math.round(value)))
}

function themeStyles(): string {
  return [
    ':root{color-scheme:light;--gv-bg:#ffffff;--gv-fg:#2b2430;--gv-muted:#6b6472;--gv-accent:#7c3aed;--gv-border:#ddd4e4;',
    '--color-primary:#973760;--color-on-primary:#fff;--bg-primary:#fbf9fa;--bg-secondary:#fff;--bg-sidebar:#f2edf4;',
    '--bg-content:#f7f2f6;--bg-content-hover:#f1e8ef;--bg-container:#f8f4f7;--bg-divider:#e5dce6;--bg-modal:#fff;',
    '--text-primary:#2d2234;--text-secondary:#554a5d;--text-tertiary:#6b5e71;--color-disabled:#756978;',
    '--border-subtle:#eae1e8;--border-strong:#c6b4c4;--green:#396347;--orange:#995028;--red:#b32f4f;',
    '--chart-high:#8b294b;--chart-medium:#9b5d12;--chart-low:#56728a;--accent-soft:#f6e6ee;--accent-border:#c58aa8;',
    '--radius-lg:13px;--radius-md:10px;--radius-sm:8px;',
    "--font-sans:'PingFang SC','Microsoft YaHei UI','Microsoft YaHei',system-ui,sans-serif;",
    "--font-code:'Inconsolata','JetBrains Mono',Consolas,monospace;}",
    'html[data-theme="dark"]{color-scheme:dark;--gv-bg:#1e1e2e;--gv-fg:#cdd6f4;--gv-muted:#a6adc8;--gv-accent:#cba6f7;--gv-border:#45475a;',
    '--color-primary:#f0adc8;--color-on-primary:#391d2b;--bg-primary:#1c1720;--bg-secondary:#261f2a;--bg-sidebar:#211b26;',
    '--bg-content:#312735;--bg-content-hover:#3b2f40;--bg-container:#2b2330;--bg-divider:#493a4c;--bg-modal:#28212c;',
    '--text-primary:#f6edf4;--text-secondary:#d6c8d5;--text-tertiary:#bdacbd;--color-disabled:#aa97aa;',
    '--border-subtle:#3d3142;--border-strong:#816b81;--green:#a7c9aa;--orange:#edb389;--red:#f2a3b4;',
    '--chart-high:#f18cae;--chart-medium:#e5ac5b;--chart-low:#8bb9d6;--accent-soft:#412d3d;--accent-border:#8d5b78;}',
  ].join('')
}

const BASE_COMPONENT_CSS = [
  'html,body{margin:0;padding:0;box-sizing:border-box;width:100%;max-width:100%;overflow:hidden;}',
  '*{box-sizing:border-box;}',
  'body{background:transparent;color:var(--gv-fg);font-family:system-ui,-apple-system,"Segoe UI",sans-serif;font-size:13px;line-height:1.55;}',
  'svg,canvas,img{max-width:100%;}',
  '.gv-canvas{display:flex;flex-direction:column;gap:10px;width:100%;max-width:100%;min-width:0;color:var(--text-primary);font-family:var(--font-sans);}',
  '.gv-card{background:var(--bg-secondary);border:1px solid var(--border-subtle);border-radius:var(--radius-md);padding:10px 12px;min-width:0;}',
  '.gv-title{margin:0;font-size:14px;font-weight:700;line-height:1.4;color:var(--text-primary);}',
  '.gv-row{display:flex;flex-wrap:wrap;gap:6px;align-items:center;min-width:0;}',
  '.gv-chip{display:inline-flex;align-items:center;gap:4px;padding:2px 8px;border-radius:999px;background:var(--bg-content);color:var(--text-secondary);font-size:12px;line-height:1.5;}',
  '.gv-badge{display:inline-flex;align-items:center;padding:1px 7px;border-radius:999px;background:var(--accent-soft);color:var(--color-primary);font-size:11px;font-weight:600;}',
  '.gv-btn{min-height:32px;padding:4px 10px;border:1px solid var(--border-subtle);border-radius:var(--radius-sm);background:var(--bg-secondary);color:var(--color-primary);font:600 12px/1.4 var(--font-sans);cursor:pointer;}',
  '.gv-btn:hover{background:var(--accent-soft);border-color:var(--accent-border);}',
  '.gv-legend{display:flex;flex-wrap:wrap;gap:8px;font-size:12px;color:var(--text-secondary);}',
  '.gv-muted{color:var(--text-secondary);}',
  '.gv-accent{color:var(--color-primary);}',
  '.gv-state{font-family:var(--font-code);font-size:12px;color:var(--text-secondary);overflow-wrap:anywhere;}',
  '@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation-duration:.01ms!important;transition-duration:.01ms!important;}}',
].join('')

const CSP = [
  "default-src 'none'",
  "script-src 'unsafe-inline'",
  "style-src 'unsafe-inline'",
  'img-src data: blob:',
  'font-src data:',
  'media-src data: blob:',
  "connect-src 'none'",
  "frame-src 'none'",
  "object-src 'none'",
  "form-action 'none'",
  "base-uri 'none'",
].join('; ')

export function buildSandboxDocument(fragment: string, options: { channel: string; theme?: string }): string {
  const channel = JSON.stringify(options.channel)
  const theme = options.theme === 'dark' ? 'dark' : 'light'
  const bridge = [
    '<script>(function(){',
    `var channel=${channel};`,
    'function report(type,height){try{parent.postMessage({channel:channel,type:type,height:height},'+"'*'"+');}catch(e){}}',
    'function measure(){var root=document.documentElement;var body=document.body;',
    'var height=Math.max(root?root.scrollHeight:0,body?body.scrollHeight:0);report("resize",height);}',
    'report("ready");',
    'if(window.ResizeObserver){var observer=new ResizeObserver(measure);observer.observe(document.documentElement);}',
    'window.addEventListener("load",measure);window.setTimeout(measure,0);',
    'window.addEventListener("message",function(e){var d=e.data||{};if(!d||d.channel!==channel||d.type!=="theme")return;',
    'document.documentElement.dataset.theme=d.theme==="dark"?"dark":"light";measure();});',
    '})();<'+'/script>',
  ].join('')
  return [
    '<!doctype html><html lang="zh-CN" data-theme="' + theme + '"><head>',
    '<meta charset="utf-8">',
    '<meta http-equiv="Content-Security-Policy" content="' + CSP + '">',
    '<meta name="viewport" content="width=device-width,initial-scale=1">',
    '<style>',
    themeStyles(),
    BASE_COMPONENT_CSS,
    '</style></head><body>',
    fragment,
    bridge,
    '</body></html>',
  ].join('')
}
