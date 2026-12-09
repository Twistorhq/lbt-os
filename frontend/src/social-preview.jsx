// Prepared by Twistor Holdings LLC.
//
// TW-1824 preview entry (fixture data, labeled as such): mounts the
// Social surfaces against ONE shared fixture backend viewed as two
// different members, so the repost fan-out and follow effects can
// be exercised in a browser the way a member would hit them — post
// and repost as Jordan, then switch to Blair's feed and watch the
// repost land on her timeline. Production wiring never uses this
// entry or the fixture client; the real routes mount the same
// screens behind RequireAuth with the live client.
import React, { useState } from 'react'
import ReactDOM from 'react-dom/client'
import SocFeedScreen from './components/social/SocFeedScreen'
import SocVideoScreen from './components/social/SocVideoScreen'
import {
  createFixtureBackend,
  createFixtureFeedClient,
} from './lib/socialFeedClient'
import { FIXTURE_MEMBERS } from './lib/socialFeed'

const backend = createFixtureBackend()
const meClient = createFixtureFeedClient(backend, FIXTURE_MEMBERS[0].user_id)
const bbClient = createFixtureFeedClient(backend, FIXTURE_MEMBERS[2].user_id)

function Preview() {
  const [view, setView] = useState('me')
  return (
    <div>
      <div
        style={{
          display: 'flex',
          gap: 8,
          padding: 12,
          fontFamily: 'sans-serif',
          fontSize: 14,
        }}
      >
        <span>Fixture preview:</span>
        <button type="button" data-view="me" onClick={() => setView('me')}>
          Jordan feed
        </button>
        <button type="button" data-view="bb" onClick={() => setView('bb')}>
          Blair feed
        </button>
        <button type="button" data-view="video" onClick={() => setView('video')}>
          Local video
        </button>
      </div>
      {view === 'me' ? <SocFeedScreen key="me" client={meClient} /> : null}
      {view === 'bb' ? <SocFeedScreen key="bb" client={bbClient} /> : null}
      {view === 'video' ? <SocVideoScreen client={meClient} /> : null}
    </div>
  )
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <Preview />
  </React.StrictMode>,
)
