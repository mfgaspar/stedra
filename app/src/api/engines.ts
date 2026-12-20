import type { Engine } from './types'

/** The coding agents a server can run, in the order the app offers them. */
export const CODING_AGENTS: { value: Exclude<Engine, 'auto'>; label: string }[] = [
  { value: 'claude', label: 'claude (Claude Code)' },
  { value: 'copilot', label: 'copilot (GitHub Copilot)' },
  { value: 'cursor', label: 'cursor (Cursor)' },
  { value: 'codex', label: 'codex (OpenAI Codex)' },
  { value: 'antigravity', label: 'antigravity (Google Antigravity)' },
]

/** Every engine choice, `auto` first; `autoLabel` says what auto resolves to where it is shown. */
export const engineChoices = (autoLabel = 'auto'): { value: Engine; label: string }[] => [
  { value: 'auto', label: autoLabel },
  ...CODING_AGENTS,
]

/** The readable name of an engine, or the name itself for one this app doesn't know. */
export const engineLabel = (engine: string): string =>
  CODING_AGENTS.find((e) => e.value === engine)?.label ?? engine
