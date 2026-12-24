import { describe, expect, it } from 'vitest'
import type { AuditEntry } from '@/api/types'
import { detailFields, summary } from '../describe'
import { actionLabel } from '../meta'

const entry = (action: string, detail: Record<string, unknown> = {}, result: AuditEntry['result'] = 'ok'): AuditEntry => ({
  id: 'aud_1',
  ts: '2026-11-27T09:30:00.000000Z',
  actor_id: 'dex|ana',
  actor_name: 'Ana Silva',
  action,
  repo_id: null,
  work_item_id: null,
  run_id: null,
  detail,
  result,
})

describe('summary', () => {
  it.each([
    ['work_item_gate', { step_id: 'clarify-gate', choice: 'approve', note: 'Looks right.' }, 'Approve at Clarify gate · “Looks right.”'],
    ['work_item_mark_completed', { reason: 'Prerequisite is intentionally deferred' }, '“Prerequisite is intentionally deferred”'],
    ['work_item_abort', { reason: 'Superseded' }, '“Superseded”'],
    ['work_item_import', { provider: 'jira', source_keys: ['ENG-1', 'ENG-2'] }, '2 items · from Jira'],
    ['work_item_create', { source: 'jira', source_key: 'ENG-1', import: true }, 'Imported from Jira · ENG-1'],
    ['work_item_create', { type: 'bug', title: 'Totals off', workflow: 'bugfix' }, 'Bug · “Totals off” · workflow bugfix'],
    ['work_item_edit', { fields: ['spec', 'start_mode'] }, 'Changed spec, start mode'],
    ['work_item_start', { auto: true }, 'Started automatically by the scheduler'],
    ['member_set', { user_id: 'u1', email: 'rui@example.com', role: 'tech_lead' }, 'rui@example.com · as Tech lead'],
    ['server_settings', { capacity: 2 }, 'Up to 2 items running at once'],
    ['grill_start', { preset: 'shipped-defaults' }, 'Shipped defaults document guidance'],
    ['execution_fallback', { kind: 'engine', requested: 'claude', effective: 'copilot', reason: 'Claude is unavailable' }, 'Engine fallback · using Copilot'],
    ['execution_fallback', { kind: 'model', requested: 'gpt-4.1', effective: 'auto', reason: 'Requested model is unavailable' }, 'Model fallback · using automatic model selection'],
  ])('%s %j', (action, detail, expected) => {
    expect(summary(entry(action, detail))).toBe(expected)
  })

  it('labels execution fallbacks', () => {
    expect(actionLabel('execution_fallback')).toBe('Execution fallback')
  })

  it('says nothing when the label already says it all', () => {
    expect(summary(entry('work_item_pause'))).toBeNull()
    expect(summary(entry('denied:approve', {}, 'denied'))).toBeNull()
  })

  it('clips long texts', () => {
    expect(summary(entry('work_item_abort', { reason: 'x'.repeat(200) }))!.length).toBeLessThan(90)
  })
})

describe('detailFields', () => {
  it('labels known fields, in order, and humanizes unknown ones', () => {
    const fields = detailFields(entry('work_item_gate', { note: 'Fine', zeta_flag: true, choice: 'approve', step_id: 'gate' }))
    expect(fields.map((f) => [f.label, f.value, f.kind])).toEqual([
      ['Choice', 'Approve', 'text'],
      ['Step', 'gate', 'code'],
      ['Note', 'Fine', 'quote'],
      ['Zeta flag', 'Yes', 'text'],
    ])
  })

  it('shows lists as lists and skips empty values', () => {
    const fields = detailFields(entry('work_item_import', { provider: 'jira', source_keys: ['A', 'B'], note: '' }))
    expect(fields).toEqual([
      { key: 'provider', label: 'Imported from', value: 'Jira', kind: 'text' },
      { key: 'source_keys', label: 'Items', value: ['A', 'B'], kind: 'list' },
    ])
  })

  it('labels execution fallback details', () => {
    const fields = detailFields(
      entry('execution_fallback', {
        kind: 'engine',
        requested: 'claude',
        effective: 'copilot',
        reason: 'Claude is unavailable',
      }),
    )
    expect(fields.map(({ label, value }) => [label, value])).toEqual([
      ['Fallback kind', 'Engine'],
      ['Requested', 'claude'],
      ['Effective', 'copilot'],
      ['Reason', 'Claude is unavailable'],
    ])
  })

  it('labels illustrative audit samples without changing real fallback details', () => {
    const sample = detailFields(
      entry('execution_fallback', {
        kind: 'engine',
        requested: 'claude',
        effective: 'copilot',
        reason: 'Claude is unavailable',
        demo_sample: true,
      }),
    )
    expect(sample.map(({ label, value }) => [label, value])).toEqual([
      ['Fallback kind', 'Engine'],
      ['Requested', 'claude'],
      ['Effective', 'copilot'],
      ['Reason', 'Claude is unavailable'],
      ['Illustrative sample', 'Yes'],
    ])

    const realFallback = detailFields(
      entry('execution_fallback', {
        kind: 'engine',
        requested: 'claude',
        effective: 'copilot',
        reason: 'Claude is unavailable',
      }),
    )
    expect(realFallback.map(({ label }) => label)).not.toContain('Illustrative sample')

    expect(detailFields(entry('work_item_start', { auto: true })).map(({ label }) => label)).not.toContain(
      'Illustrative sample',
    )
  })
})
