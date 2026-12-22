/*
 * The one Monaco setup: the local `monaco-editor` package (no CDN) with Vite-bundled workers,
 * MonacoEnvironment set once, and the app's two editor themes (JSON on the canvas, YAML) read
 * from the CSS tokens. Only lazily loaded components import this (JsonViewer, YamlEditor), so
 * Monaco stays out of the main chunk.
 */
import { loader } from '@monaco-editor/react'
import * as monaco from 'monaco-editor'
import EditorWorker from 'monaco-editor/editor/editor.worker?worker'
import JsonWorker from 'monaco-editor/language/json/json.worker?worker'

declare global {
  interface Window {
    MonacoEnvironment?: { getWorker(workerId: string, label: string): Worker }
  }
}

window.MonacoEnvironment = {
  getWorker(_id: string, label: string) {
    return label === 'json' ? new JsonWorker() : new EditorWorker()
  },
}

loader.config({ monaco })

const hex2 = (n: number) => Math.round(n).toString(16).padStart(2, '0')

/**
 * A CSS token as `#rrggbb` (Monaco wants hex). tokens.css is the only source: a hex value is
 * used as is; any other colour (rgb(), a name) is resolved by the browser on a probe element.
 * Undefined when the token isn't set, and Monaco keeps its base theme's colour.
 */
export function tokenHex(name: string): string | undefined {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  if (!v) return undefined
  if (/^#[0-9a-f]{3,8}$/i.test(v)) return v
  const probe = document.createElement('span')
  probe.style.color = v
  document.body.appendChild(probe)
  const rgb = getComputedStyle(probe).color.match(/\d+(\.\d+)?/g)
  probe.remove()
  return rgb && rgb.length >= 3 ? `#${rgb.slice(0, 3).map(Number).map(hex2).join('')}` : undefined
}

const withoutUnset = <T,>(entries: [string, T | undefined][]) =>
  Object.fromEntries(entries.filter((e): e is [string, T] => e[1] !== undefined))

export const JSON_THEME = 'stedra-canvas'
export const YAML_THEME = 'stedra-yaml'

let defined = false

/** Define both themes once (call from `beforeMount`). */
export function defineThemes(m: typeof monaco = monaco) {
  if (defined) return
  defined = true
  const colors = withoutUnset([
    ['editor.background', tokenHex('--canvas')],
    ['editor.foreground', tokenHex('--term-text')],
    ['editorLineNumber.foreground', tokenHex('--term-system')],
    ['editorGutter.background', tokenHex('--canvas')],
  ])
  // Token rules want hex without `#`; a token that isn't set leaves the base theme's colour.
  const rule = (token: string, name: string) => ({ token, foreground: tokenHex(name)?.replace(/^#/, '') })
  m.editor.defineTheme(JSON_THEME, {
    base: 'vs-dark',
    inherit: true,
    rules: [
      rule('string.key.json', '--term-tool'),
      rule('string.value.json', '--term-result'),
      rule('number.json', '--term-text'),
      rule('keyword.json', '--term-system'),
      rule('delimiter', '--term-system'),
    ],
    colors,
  })
  // YAML tokens: keys are `type`, values `string`/`number`/`keyword`.
  m.editor.defineTheme(YAML_THEME, {
    base: 'vs-dark',
    inherit: true,
    rules: [
      rule('type', '--term-tool'),
      rule('string', '--term-result'),
      rule('number', '--term-text'),
      rule('keyword', '--term-error'),
      rule('comment', '--term-system'),
      rule('operators', '--term-system'),
    ],
    colors,
  })
}

export { monaco }
