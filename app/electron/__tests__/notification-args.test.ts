import { describe, expect, it } from 'vitest'
import { notificationRequestFromArgs } from '../notification-args'

describe('notificationRequestFromArgs', () => {
  it('turns a CLI notification argument into a branded notification request', () => {
    expect(
      notificationRequestFromArgs([
        '/Applications/Stedra.app/Contents/MacOS/Stedra',
        '--stedra-notify',
        'automated on billing-engine-v2 failed at implement',
      ]),
    ).toEqual({
      title: 'Stedra',
      body: 'automated on billing-engine-v2 failed at implement',
    })
  })

  it('returns null when the process was not started for a notification', () => {
    expect(notificationRequestFromArgs(['Stedra'])).toBeNull()
  })
})
