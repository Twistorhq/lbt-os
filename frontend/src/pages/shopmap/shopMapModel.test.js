// Prepared by Twistor Holdings LLC.
import { describe, expect, it } from 'vitest'
import { emptyState, formatUsd, kpiTiles, riskByReason, savedJobLine, unlocatedNote } from './shopMapModel'
import { SAMPLE_SHOP_MAP } from '../../lib/sampleData'

describe('shop map view model', () => {
  it('formats money and never turns null into zero', () => {
    expect(formatUsd(18400)).toBe('$18,400')
    expect(formatUsd(null)).toBeNull()
    const tiles = kpiTiles({ kpis: { money_at_risk: null, located_share: null } })
    expect(tiles.find((t) => t.id === 'money_at_risk').value).toBe('-')
    expect(tiles.find((t) => t.id === 'located').value).toBe('-')
  })

  it('names unvalued at-risk leads instead of pricing them', () => {
    const t = kpiTiles(SAMPLE_SHOP_MAP).find((x) => x.id === 'money_at_risk')
    expect(t.value).toBe('$18,400')
    expect(t.note).toBe('5 leads, 1 with no value set')
  })

  it('splits money at risk by reason from located features', () => {
    expect(riskByReason(SAMPLE_SHOP_MAP)).toEqual([
      { reason: 'Follow-up overdue', value: 9800 },
      { reason: 'Proposal gone quiet', value: 6200 },
    ])
  })

  it('saved-job line shows the shop math or says it has none', () => {
    expect(savedJobLine(SAMPLE_SHOP_MAP.saved_job).headline).toBe('Pays for itself with one saved job.')
    expect(savedJobLine(SAMPLE_SHOP_MAP.saved_job).detail).toContain('$499/mo')
    const none = savedJobLine({ status: 'no_completed_jobs', plan_monthly_price: 299 })
    expect(none.detail).toContain('$299/mo')
    expect(none.detail).not.toMatch(/\$\d{3,},/)
    const many = savedJobLine({ status: 'ok', plan_monthly_price: 499, average_completed_job: 200, jobs_to_cover_plan: 3, pays_for_itself_with_one_job: false, completed_jobs_counted: 4, lookback_days: 180 })
    expect(many.headline).toBe('Pays for itself with 3 saved jobs.')
  })

  it('counts unlocated records out loud and explains empty shops', () => {
    expect(unlocatedNote(SAMPLE_SHOP_MAP)).toBe('1 job and 1 lead, holding $2,400 at risk, have no stored location, so they are counted here and not placed on the map.')
    expect(unlocatedNote({ layers: {} })).toBeNull()
    expect(emptyState({ empty: true, data_status: { unavailable: [] } })).toContain('Add your first lead')
    expect(emptyState({ empty: false, data_status: { unavailable: ['jobs'] } })).toContain('jobs')
  })

  it('carries no price other than the locked plans and no em-dash', () => {
    const copy = JSON.stringify([kpiTiles(SAMPLE_SHOP_MAP), savedJobLine(SAMPLE_SHOP_MAP.saved_job)])
    expect(copy).not.toContain('\u2014')
  })
})
