// Harness only (not committed): SocHome on the repo's fixture client.
import React from 'react'
import ReactDOM from 'react-dom/client'
import SocHome from '/home/claude/lbt-os/frontend/src/components/social/SocHome'
import { createFixtureBackend, createFixtureFeedClient } from '/home/claude/lbt-os/frontend/src/lib/socialFeedClient'
import { FIXTURE_MEMBERS } from '/home/claude/lbt-os/frontend/src/lib/socialFeed'
const backend = createFixtureBackend()
const raw = createFixtureFeedClient(backend, FIXTURE_MEMBERS[0].user_id)
// Count every call that reaches the fixture "network".
window.__calls = {}
const client = {}
for (const k of Object.keys(raw)) {
  const v = raw[k]
  client[k] = typeof v === 'function' ? (...a) => { window.__calls[k] = (window.__calls[k] || 0) + 1; return v.apply(raw, a) } : v
}
window.__client = client
ReactDOM.createRoot(document.getElementById('root')).render(<SocHome client={client} />)
