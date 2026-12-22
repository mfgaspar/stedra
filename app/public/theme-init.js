// Applies the saved/system theme before first paint (mirrors ThemeProvider; no inline script: CSP).
;(function () {
  var saved = null
  try {
    saved = localStorage.getItem('stedra.theme.preference')
  } catch (_) {}
  var dark = saved === 'dark' || (saved !== 'light' && window.matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
})()
