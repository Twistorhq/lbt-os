// Prepared by Twistor Holdings LLC.
//
// Compliance (Denver only): classify a job by permit trigger and trade,
// see the lane and the exact credential it needs, and read the audit
// trail of routing decisions with what was verified and when.
// The rule table is verified for Denver, CO only. Nothing here bids,
// quotes, contracts, pulls permits, or handles homeowner money.

import { useMemo, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { complianceApi } from '../lib/api'

export const PROPERTY_TYPES = [
  { id: 'one-two-family', label: 'House or duplex' },
  { id: 'townhouse', label: 'Townhouse' },
  { id: 'multifamily', label: 'Multifamily' },
  { id: 'commercial', label: 'Commercial' },
]

export const LANE_COPY = {
  handyman: { label: 'Handyman lane', tone: 'bg-emerald-50 text-emerald-800', note: 'No trade license required for this scope in Denver.' },
  licensed: { label: 'Licensed lane', tone: 'bg-amber-50 text-amber-900', note: 'Only a provider holding the named credential may do this work.' },
  blocked: { label: 'Blocked', tone: 'bg-red-50 text-red-800', note: 'Twistor will not route this job as described.' },
}

export function taskLabel(task) {
  return task.replace(/-/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

export function buildJob({ tasks, propertyType, yearBuilt, systemTons, refrigerantClass }) {
  const n = (v) => (v === '' || v === null || v === undefined ? null : Number(v))
  return {
    job_id: `classify-${Date.now()}`,
    jurisdiction: 'denver-co',
    property_type: propertyType,
    year_built: n(yearBuilt),
    tasks: tasks.map((task) => ({
      task,
      system_tons: n(systemTons),
      refrigerant_equipment_class: refrigerantClass || null,
    })),
  }
}

export default function Compliance() {
  const [tasks, setTasks] = useState([])
  const [propertyType, setPropertyType] = useState('one-two-family')
  const [yearBuilt, setYearBuilt] = useState('')
  const [systemTons, setSystemTons] = useState('')
  const [refrigerantClass, setRefrigerantClass] = useState('')
  const { data: rules, error: rulesError } = useQuery({
    queryKey: ['compliance-rules'],
    queryFn: () => complianceApi.rules().then((r) => r.data),
  })
  const { data: audit = [] } = useQuery({
    queryKey: ['compliance-audit'],
    queryFn: () => complianceApi.audit(50).then((r) => r.data),
  })
  const classify = useMutation({
    mutationFn: (job) => complianceApi.classify(job).then((r) => r.data),
  })
  const taskOptions = useMemo(() => (rules?.task_rules || []).map((r) => r.task).sort(), [rules])
  const toggle = (t) => setTasks((cur) => (cur.includes(t) ? cur.filter((x) => x !== t) : [...cur, t]))
  const result = classify.data
  const lane = result ? LANE_COPY[result.lane] : null

  return (
    <div className="space-y-6">
      <header>
        <h1 className="page-title">Compliance</h1>
        <p className="page-copy">Which lane a job belongs in, and the exact credential it needs.</p>
      </header>
      <p role="note" className="rounded-xl border border-slate-300 bg-slate-50 p-3 text-sm text-slate-700" data-testid="denver-only">
        Denver, CO only. These rules are verified for Denver{rules?.version ? ` (rule table ${rules.version})` : ''} and do not apply in any other city.
      </p>
      {rulesError && <div role="alert" className="rounded-xl bg-red-50 p-4 text-sm text-red-800">The rule table did not load.</div>}

      <section className="card-surface space-y-4 p-5" aria-label="Classify a job">
        <h2 className="text-lg font-semibold text-slate-900">Classify a job</h2>
        <fieldset>
          <legend className="text-sm font-semibold text-slate-700">Work involved</legend>
          <div className="mt-2 flex flex-wrap gap-2">
            {taskOptions.map((t) => (
              <button key={t} type="button" aria-pressed={tasks.includes(t)} onClick={() => toggle(t)}
                className={`rounded-full border px-3 py-1 text-xs ${tasks.includes(t) ? 'border-slate-900 bg-slate-900 text-white' : 'border-slate-300 text-slate-700'}`}>
                {taskLabel(t)}
              </button>
            ))}
          </div>
        </fieldset>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="text-sm">Property
            <select className="input mt-1 w-full" value={propertyType} onChange={(e) => setPropertyType(e.target.value)}>
              {PROPERTY_TYPES.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
            </select>
          </label>
          <label className="text-sm">Year built
            <input className="input mt-1 w-full" inputMode="numeric" value={yearBuilt} onChange={(e) => setYearBuilt(e.target.value)} />
          </label>
          <label className="text-sm">System tons
            <input className="input mt-1 w-full" inputMode="decimal" value={systemTons} onChange={(e) => setSystemTons(e.target.value)} />
          </label>
          <label className="text-sm">Refrigerant equipment
            <select className="input mt-1 w-full" value={refrigerantClass} onChange={(e) => setRefrigerantClass(e.target.value)}>
              <option value="">Not sure</option>
              <option value="type-i">Type I (small appliance)</option>
              <option value="type-ii">Type II (high pressure)</option>
              <option value="type-iii">Type III (low pressure)</option>
            </select>
          </label>
        </div>
        <button type="button" className="btn-primary" disabled={!tasks.length || classify.isPending}
          onClick={() => classify.mutate(buildJob({ tasks, propertyType, yearBuilt, systemTons, refrigerantClass }))}>
          Classify
        </button>
        {classify.isError && <p role="alert" className="text-sm text-red-700">Classification failed. Check the details and try again.</p>}
        {result && lane && (
          <div className={`rounded-xl p-4 ${lane.tone}`} data-testid="classification-result">
            <p className="font-semibold">{lane.label}</p>
            <p className="text-sm">{lane.note}</p>
            {result.credentials_required?.length > 0 && (
              <p className="mt-2 text-sm">Credential required: <b>{result.credentials_required.join(', ')}</b></p>
            )}
            <ul className="mt-2 list-disc pl-5 text-sm">
              {result.tasks.map((t) => (
                <li key={t.task}>{taskLabel(t.task)}: {t.lane}{t.credential_required ? `, ${t.credential_required}` : ''}{t.reasons?.length ? ` (${t.reasons.join('; ')})` : ''}</li>
              ))}
            </ul>
          </div>
        )}
      </section>

      <section className="card-surface p-5" aria-label="Audit trail">
        <h2 className="text-lg font-semibold text-slate-900">Audit trail</h2>
        <p className="text-sm text-slate-600">Every routing decision, with the rule table version and what was verified.</p>
        {audit.length === 0 ? (
          <p className="mt-3 text-sm text-slate-500" data-testid="audit-empty">No routing decisions yet.</p>
        ) : (
          <ul className="mt-3 divide-y divide-slate-200" data-testid="audit-list">
            {[...audit].reverse().map((rec) => (
              <li key={rec.audit_id} className="py-3 text-sm">
                <div className="flex flex-wrap justify-between gap-2">
                  <span className="font-semibold">{rec.job?.job_id}: {LANE_COPY[rec.classification?.lane]?.label || rec.classification?.lane}</span>
                  <span className="text-slate-500">{new Date(rec.recorded_at).toLocaleString()} · rules {rec.rule_table_version}</span>
                </div>
                {(rec.decisions || []).map((d) => (
                  <div key={d.provider_id} className="mt-1 text-slate-700">
                    {d.provider_id}: <b>{d.decision.replace(/_/g, ' ')}</b>
                    {d.verification_summary?.length > 0 && <span className="text-slate-500">. Checked: {d.verification_summary.join('; ')}</span>}
                  </div>
                ))}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
