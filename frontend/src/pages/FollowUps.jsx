// Prepared by Twistor Holdings LLC.
//
// Follow-ups: the warm leads that are due, oldest first, each with a
// plain draft the owner copies and sends from their own phone or inbox.
// Twistor sends nothing from here; "Mark contacted" records that the
// owner reached out. Below: the website form key and embed snippet so
// leads arrive on their own.

import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { intakeApi, leadsApi } from '../lib/api'

const API_BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')

export function embedSnippet(rawKey, apiBase = API_BASE) {
  return `<form id="twistor-lead" onsubmit="event.preventDefault();fetch('${apiBase}/api/v1/intake/leads',{method:'POST',headers:{'Content-Type':'application/json','X-Twistor-Intake-Key':'${rawKey}'},body:JSON.stringify(Object.fromEntries(new FormData(this)))}).then(()=>{this.innerHTML='Thanks, we will be in touch shortly.'})">
  <input name="name" placeholder="Name" required>
  <input name="phone" placeholder="Phone">
  <input name="email" placeholder="Email">
  <input name="service_interest" placeholder="What do you need?">
  <input name="company_website" tabindex="-1" autocomplete="off" style="display:none">
  <button type="submit">Request service</button>
</form>`
}

export function overdueLabel(minutes) {
  if (minutes < 60) return `${minutes} min overdue`
  if (minutes < 60 * 48) return `${Math.floor(minutes / 60)} hr overdue`
  return `${Math.floor(minutes / 1440)} days overdue`
}

export default function FollowUps() {
  const qc = useQueryClient()
  const [newKey, setNewKey] = useState(null)
  const [copied, setCopied] = useState(null)
  const { data, isLoading, error } = useQuery({
    queryKey: ['follow-ups-due'],
    queryFn: () => intakeApi.dueFollowUps().then((r) => r.data),
  })
  const { data: keys = [] } = useQuery({
    queryKey: ['intake-keys'],
    queryFn: () => intakeApi.listKeys().then((r) => r.data),
  })
  const contacted = useMutation({
    mutationFn: (item) => leadsApi.update(item.lead_id, {
      contacted_at: new Date().toISOString(),
      ...(item.status === 'new' ? { status: 'contacted' } : {}),
    }),
    onSuccess: () => { qc.invalidateQueries(['follow-ups-due']); qc.invalidateQueries(['shop-map']) },
  })
  const createKey = useMutation({
    mutationFn: () => intakeApi.createKey('Website form'),
    onSuccess: (r) => { setNewKey(r.data.key); qc.invalidateQueries(['intake-keys']) },
  })
  const revokeKey = useMutation({
    mutationFn: (id) => intakeApi.revokeKey(id),
    onSuccess: () => qc.invalidateQueries(['intake-keys']),
  })
  const copy = async (id, text) => {
    try { await navigator.clipboard.writeText(text); setCopied(id) } catch { setCopied(null) }
  }
  const due = data?.due || []
  const activeKeys = keys.filter((k) => !k.revoked_at)

  return (
    <div className="space-y-6">
      <header>
        <h1 className="page-title">Follow-ups</h1>
        <p className="page-copy">Warm leads that are due, oldest first. Copy the draft, send it your way, then mark it contacted.</p>
      </header>

      {error && <div role="alert" className="rounded-xl bg-red-50 p-4 text-sm text-red-800">Follow-ups did not load. Try again in a moment.</div>}
      {isLoading && <p className="text-sm text-slate-500">Loading follow-ups.</p>}
      {!isLoading && !error && due.length === 0 && (
        <p className="card-surface p-5 text-sm text-slate-600" data-testid="followups-empty">Nothing is due. New website leads show up here 15 minutes after they arrive.</p>
      )}

      <ul className="space-y-3">
        {due.map((item) => (
          <li key={item.lead_id} className="card-surface p-4" data-testid="followup-item">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <span className="font-semibold text-slate-900">{item.name}</span>
              <span className="text-xs font-semibold text-red-600">{overdueLabel(item.minutes_overdue)}</span>
            </div>
            <p className="mt-2 rounded-lg bg-slate-50 p-3 text-sm text-slate-700">{item.draft}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              <button type="button" className="btn-secondary" onClick={() => copy(item.lead_id, item.draft)}>
                {copied === item.lead_id ? 'Copied' : `Copy ${item.channel_hint === 'email' ? 'email' : 'text'}`}
              </button>
              <button type="button" className="btn-primary" disabled={contacted.isPending} onClick={() => contacted.mutate(item)}>Mark contacted</button>
            </div>
          </li>
        ))}
      </ul>

      <section className="card-surface p-5 space-y-3" aria-label="Website lead form">
        <h2 className="text-lg font-semibold text-slate-900">Get leads from your website</h2>
        <p className="text-sm text-slate-600">Create a form key, paste the form on your site, and new requests land in Leads and here.</p>
        {newKey && (
          <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm" data-testid="intake-new-key">
            <p className="font-semibold text-amber-900">Copy this form now. The key is shown only once.</p>
            <pre className="mt-2 overflow-x-auto whitespace-pre-wrap break-all text-xs">{embedSnippet(newKey)}</pre>
            <button type="button" className="btn-secondary mt-2" onClick={() => copy('snippet', embedSnippet(newKey))}>{copied === 'snippet' ? 'Copied' : 'Copy form'}</button>
          </div>
        )}
        <button type="button" className="btn-primary" disabled={createKey.isPending} onClick={() => createKey.mutate()}>Create form key</button>
        {activeKeys.length > 0 && (
          <ul className="text-sm text-slate-600">
            {activeKeys.map((k) => (
              <li key={k.id} className="flex items-center justify-between py-1">
                <span>{k.label}, created {new Date(k.created_at).toLocaleDateString()}</span>
                <button type="button" className="text-red-600 underline" onClick={() => revokeKey.mutate(k.id)}>Turn off</button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
