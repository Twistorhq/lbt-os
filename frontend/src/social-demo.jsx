// Prepared by Twistor Holdings LLC.
//
// TW-1825 demo entry (live local demo): mounts the REAL
// SocFeedScreen and SocVideoScreen — the production components —
// against Dre's real FastAPI social router on the localhost
// backend (Vite proxies /api to http://localhost:8000, router
// mounted at /api/v1). Every byte comes over HTTP from the
// seeded demo store behind that router; there is no fixture data
// in this path. The member switcher is data-driven from
// GET /social/demo/members, and switching re-mounts the screens
// with a new demo client (X-Demo-Member header), so the founder
// can post as one member, switch, and watch the repost and
// follow effects land as another. If the backend is down the
// page says so plainly and never invents members. Production
// entries never use this entry or the demo client.
import React, { useEffect, useMemo, useState } from 'react'
import ReactDOM from 'react-dom/client'
import SocFeedScreen from './components/social/SocFeedScreen'
import SocVideoScreen from './components/social/SocVideoScreen'
import SocHome from './components/social/SocHome'
import { createDemoFeedClient, fetchDemoMembers } from './lib/socialFeedClient'

function Demo() {
  const [load, setLoad] = useState({ status: 'loading', members: [], error: null })
  const [attempt, setAttempt] = useState(0)
  const [selectedId, setSelectedId] = useState(null)
  const [view, setView] = useState('feed')

  useEffect(() => {
    let cancelled = false
    setLoad((prev) => ({ ...prev, status: 'loading', error: null }))
    fetchDemoMembers()
      .then((members) => {
        if (cancelled) return
        setLoad({ status: 'ready', members, error: null })
        setSelectedId((prev) =>
          members.some((m) => m.userId === prev)
            ? prev
            : (members[0]?.userId ?? null),
        )
      })
      .catch((err) => {
        if (cancelled) return
        setLoad({ status: 'error', members: [], error: err })
      })
    return () => {
      cancelled = true
    }
  }, [attempt])

  const selected = load.members.find((m) => m.userId === selectedId) || null
  const client = useMemo(
    () => (selected ? createDemoFeedClient(selected.userId) : null),
    [selected],
  )

  return (
    <div>
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          gap: 8,
          padding: 12,
          fontFamily: 'sans-serif',
          fontSize: 14,
        }}
      >
        <strong>Live local demo — real backend, demo data</strong>
        <span>
          Twistor Social on localhost: real FastAPI backend at
          http://localhost:8000 (via the /api/v1 proxy), seeded demo members,
          no Clerk sign-in. Not the fixture preview.
        </span>
      </div>

      {load.status === 'loading' ? (
        <p style={{ padding: 12, fontFamily: 'sans-serif' }} role="status">
          Loading demo members from the local backend…
        </p>
      ) : null}

      {load.status === 'error' ? (
        <div style={{ padding: 12, fontFamily: 'sans-serif' }} role="alert">
          <p>
            The local backend did not answer the demo members request
            (GET /api/v1/social/demo/members). No members are shown, because
            this demo never fakes them. Start the backend on
            http://localhost:8000, then retry.
          </p>
          <p>{load.error ? String(load.error.message || load.error) : null}</p>
          <button type="button" onClick={() => setAttempt((n) => n + 1)}>
            Retry
          </button>
        </div>
      ) : null}

      {load.status === 'ready' && load.members.length === 0 ? (
        <p style={{ padding: 12, fontFamily: 'sans-serif' }} role="alert">
          The local backend answered with no demo members, so there is no
          one to view the demo as yet.
        </p>
      ) : null}

      {load.status === 'ready' && selected && client ? (
        <>
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: 8,
              padding: '0 12px 12px',
              fontFamily: 'sans-serif',
              fontSize: 14,
            }}
          >
            <span>View as:</span>
            {load.members.map((member) => (
              <button
                key={member.userId}
                type="button"
                data-member={member.userId}
                aria-pressed={member.userId === selectedId && view === 'feed'}
                onClick={() => {
                  setSelectedId(member.userId)
                  setView('feed')
                }}
              >
                {member.displayName} feed
                {member.homeMetro ? ` (${member.homeMetro})` : ''}
              </button>
            ))}
            <button
              type="button"
              data-view="video"
              aria-pressed={view === 'video'}
              onClick={() => setView('video')}
            >
              Local video
            </button>
            <button
              type="button"
              data-view="home"
              aria-pressed={view === 'home'}
              onClick={() => setView('home')}
            >
              Home (redesign: reels, swipe, desktop tabs)
            </button>
          </div>
          {view === 'feed' ? (
            <SocFeedScreen key={selected.userId} client={client} />
          ) : null}
          {view === 'video' ? (
            <SocVideoScreen key={`video-${selected.userId}`} client={client} />
          ) : null}
          {view === 'home' ? (
            <SocHome key={`home-${selected.userId}`} client={client} contained />
          ) : null}
        </>
      ) : null}
    </div>
  )
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <Demo />
  </React.StrictMode>,
)
