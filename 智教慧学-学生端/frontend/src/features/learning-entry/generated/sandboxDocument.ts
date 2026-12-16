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

function themeStyles(theme: string): string {
  const dark = theme === 'dark'
  return dark
    ? ':root{color-scheme:dark;--gv-bg:#1e1e2e;--gv-fg:#cdd6f4;--gv-muted:#a6adc8;--gv-accent:#cba6f7;--gv-border:#45475a;}'
    : ':root{color-scheme:light;--gv-bg:#ffffff;--gv-fg:#2b2430;--gv-muted:#6b6472;--gv-accent:#7c3aed;--gv-border:#ddd4e4;}'
}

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
    '})();<'+'/script>',
  ].join('')
  return [
    '<!doctype html><html lang="zh-CN" data-theme="' + theme + '"><head>',
    '<meta charset="utf-8">',
    '<meta http-equiv="Content-Security-Policy" content="' + CSP + '">',
    '<meta name="viewport" content="width=device-width,initial-scale=1">',
    '<style>',
    themeStyles(theme),
    'html,body{margin:0;padding:0;box-sizing:border-box;}',
    '*{box-sizing:border-box;}',
    'body{background:transparent;color:var(--gv-fg);font-family:system-ui,-apple-system,"Segoe UI",sans-serif;font-size:14px;line-height:1.6;}',
    '@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation-duration:.01ms!important;transition-duration:.01ms!important;}}',
    '</style></head><body>',
    fragment,
    bridge,
    '</body></html>',
  ].join('')
}
