/**
 * Social theme (TW-1828): the member's light / dark choice.
 *
 * One small store every Social surface reads through useSocialTheme:
 * - first visit: the device's prefers-color-scheme decides;
 * - the member's toggle (top bar) wins from then on and is saved in
 *   local storage, keyed by member once the member is known, so two
 *   members on one device keep their own choice. The profile row has
 *   no settings field for this (ProfileIn is a closed shape), so the
 *   choice is device-local by design until a profile setting exists.
 * - storage failures (private mode, blocked storage) never break the
 *   page: the theme still switches for the session.
 *
 * The theme is applied as data-social-theme on the Social screen root
 * and on <html>, so page chrome outside the screen matches. The venue
 * scheme (door mode, live check-in, local video) is context-switched
 * and stays dark in both themes; tokens.css owns that rule.
 *
 * Prepared by Twistor Holdings LLC
 */
import { useSyncExternalStore } from 'react'

export const THEMES = ['light', 'dark']
export const THEME_STORAGE_KEY = 'twistor.social.theme'

let memberKey = null
let current = null
const listeners = new Set()

function storage() {
  try {
    return typeof window !== 'undefined' ? window.localStorage : null
  } catch {
    return null
  }
}

function keyFor(memberId) {
  return memberId ? `${THEME_STORAGE_KEY}:${memberId}` : THEME_STORAGE_KEY
}

function readSaved(memberId) {
  const store = storage()
  if (!store) return null
  try {
    const value = store.getItem(keyFor(memberId))
    return THEMES.includes(value) ? value : null
  } catch {
    return null
  }
}

export function systemTheme() {
  try {
    if (
      typeof window !== 'undefined' &&
      window.matchMedia &&
      window.matchMedia('(prefers-color-scheme: dark)').matches
    ) {
      return 'dark'
    }
  } catch {
    // fall through to light
  }
  return 'light'
}

function apply(theme) {
  if (typeof document !== 'undefined' && document.documentElement) {
    document.documentElement.setAttribute('data-social-theme', theme)
  }
}

function emit() {
  for (const fn of listeners) fn()
}

export function getTheme() {
  if (current === null) {
    current = readSaved(memberKey) || readSaved(null) || systemTheme()
    apply(current)
  }
  return current
}

export function setTheme(theme) {
  if (!THEMES.includes(theme)) return
  current = theme
  apply(theme)
  const store = storage()
  if (store) {
    try {
      store.setItem(keyFor(memberKey), theme)
      // The unkeyed entry is the first-paint hint before the member
      // loads; the keyed entry is the member's own choice.
      store.setItem(keyFor(null), theme)
    } catch {
      // session-only switch
    }
  }
  emit()
}

export function toggleTheme() {
  setTheme(getTheme() === 'dark' ? 'light' : 'dark')
}

/**
 * Bind the store to a member: their saved choice (if any) takes
 * over. Without one, the current theme stays and is not written.
 */
export function bindThemeMember(memberId) {
  if (!memberId || memberId === memberKey) return
  memberKey = memberId
  const saved = readSaved(memberId)
  if (saved && saved !== current) {
    current = saved
    apply(saved)
    emit()
  }
}

/** Test seam: forget state so each test starts from first visit. */
export function resetThemeForTests() {
  memberKey = null
  current = null
  listeners.clear()
}

function subscribe(fn) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

export function useSocialTheme() {
  const theme = useSyncExternalStore(subscribe, getTheme, getTheme)
  return [theme, setTheme]
}
