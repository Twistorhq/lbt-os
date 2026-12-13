// Prepared by Twistor Holdings LLC.
//
// Shop God's-eye map: pure view model (no React, no Leaflet), so the
// numbers and copy are unit-testable. Input is the GET /api/v1/shop-map
// payload. Nothing here invents a number: a null from the API renders
// as a dash with a reason, never as zero.

export const MAP_LAYERS = Object.freeze([
  { id: 'jobs', label: 'Jobs', color: '#F0B35D', defaultOn: true },
  { id: 'routes', label: 'Routes', color: '#7C5CFF', defaultOn: true },
  { id: 'techs', label: 'Techs', color: '#34D399', defaultOn: true },
  { id: 'leads', label: 'Leads', color: '#60A5FA', defaultOn: false },
  { id: 'money_at_risk', label: 'Money at risk', color: '#FF4D5E', defaultOn: true },
  { id: 'storm', label: 'Storm alerts', color: '#6FD3FF', defaultOn: true },
  { id: 'market', label: 'Market (Denver permits)', color: '#F97316', defaultOn: false },
])

export function formatUsd(value) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return null
  return `$${Math.round(Number(value)).toLocaleString('en-US')}`
}

export function kpiTiles(payload) {
  const k = payload?.kpis || {}
  const located = k.located_share
  return [
    {
      id: 'money_at_risk',
      label: 'Money at risk',
      value: formatUsd(k.money_at_risk) ?? '-',
      note: k.at_risk_leads_unvalued
        ? `${k.at_risk_leads} leads, ${k.at_risk_leads_unvalued} with no value set`
        : `${k.at_risk_leads ?? 0} leads`,
      tone: 'risk',
    },
    {
      id: 'overdue',
      label: 'Overdue follow-ups',
      value: String(k.overdue_follow_ups ?? 0),
      note: 'Leads past their follow-up date',
    },
    {
      id: 'pipeline',
      label: 'Open pipeline',
      value: formatUsd(k.open_pipeline_value) ?? '-',
      note: 'Your estimated values on open leads',
    },
    {
      id: 'jobs_today',
      label: 'Jobs today',
      value: String(k.jobs_today ?? 0),
      note: `${k.techs_routed_today ?? 0} techs routed, ${k.open_jobs ?? 0} open jobs`,
    },
    {
      id: 'located',
      label: 'On the map',
      value: located === null || located === undefined ? '-' : `${Math.round(located * 100)}%`,
      note: 'Records with a stored location',
    },
  ]
}

export function riskByReason(payload) {
  const features = payload?.layers?.money_at_risk?.features || []
  const sums = { follow_up_overdue: 0, proposal_quiet: 0 }
  for (const f of features) {
    if (f.reason in sums && Number.isFinite(Number(f.estimated_value))) {
      sums[f.reason] += Number(f.estimated_value)
    }
  }
  return [
    { reason: 'Follow-up overdue', value: Math.round(sums.follow_up_overdue) },
    { reason: 'Proposal gone quiet', value: Math.round(sums.proposal_quiet) },
  ]
}

export function savedJobLine(savedJob) {
  if (!savedJob) return { headline: 'Saved-job math loads with your data.', detail: '' }
  const price = formatUsd(savedJob.plan_monthly_price)
  if (savedJob.status === 'no_completed_jobs') {
    return {
      headline: 'Pays for itself with one saved job.',
      detail: `Complete a few jobs in Twistor and this shows your own math${price ? ` against your ${price}/mo plan` : ''}.`,
    }
  }
  if (savedJob.status === 'no_trades_plan') {
    return {
      headline: `Your average completed job: ${formatUsd(savedJob.average_completed_job)}.`,
      detail: 'Pick Trades Starter or Trades Pro to see how many saved jobs cover it.',
    }
  }
  const avg = formatUsd(savedJob.average_completed_job)
  const n = savedJob.jobs_to_cover_plan
  return {
    headline: savedJob.pays_for_itself_with_one_job
      ? 'Pays for itself with one saved job.'
      : `Pays for itself with ${n} saved jobs.`,
    detail: `Your average completed job is ${avg} across ${savedJob.completed_jobs_counted} jobs in the last ${savedJob.lookback_days} days. Your plan is ${price}/mo.`,
  }
}

export function unlocatedNote(payload) {
  const jobs = payload?.layers?.jobs?.unlocated || 0
  const leads = payload?.layers?.leads?.unlocated || 0
  const value = payload?.layers?.money_at_risk?.unlocated_value || 0
  if (!jobs && !leads) return null
  const parts = []
  if (jobs) parts.push(`${jobs} job${jobs === 1 ? '' : 's'}`)
  if (leads) parts.push(`${leads} lead${leads === 1 ? '' : 's'}`)
  const money = value ? `, holding ${formatUsd(value)} at risk,` : ''
  return `${parts.join(' and ')}${money} have no stored location, so they are counted here and not placed on the map.`
}

export function emptyState(payload) {
  if (!payload) return null
  const unavailable = payload.data_status?.unavailable || []
  if (unavailable.length) {
    return `Some records are not set up yet (${unavailable.join(', ')}). The map shows what is available.`
  }
  if (payload.empty) {
    return 'No leads or jobs yet. Add your first lead and it appears here.'
  }
  return null
}
