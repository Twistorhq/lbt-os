/**
 * Social theme store (TW-1828): first visit follows the device,
 * the member's toggle wins after that and persists per member, and
 * storage failures never break the switch.
 *
 * Prepared by Twistor Holdings LLC
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import {
  THEME_STORAGE_KEY,
  bindThemeMember,
  getTheme,
  resetThemeForTests,
  setTheme,
  toggleTheme,
} from '../socialTheme'

function mockMatchMedia(dark) {
  window.matchMedia = (query) => ({
    matches: dark && query === '(prefers-color-scheme: dark)',
    media: query,
    addEventListener() {},
    removeEventListener() {},
  })
}

describe('socialTheme', () => {
  beforeEach(() => {
    resetThemeForTests()
    window.localStorage.clear()
  })

  afterEach(() => {
    delete window.matchMedia
  })

  it('first visit follows prefers-color-scheme: dark', () => {
    mockMatchMedia(true)
    expect(getTheme()).toBe('dark')
    expect(document.documentElement.getAttribute('data-social-theme')).toBe('dark')
  })

  it('first visit with no media support is light', () => {
    expect(getTheme()).toBe('light')
  })

  it('a saved choice beats the device setting', () => {
    mockMatchMedia(true)
    window.localStorage.setItem(THEME_STORAGE_KEY, 'light')
    expect(getTheme()).toBe('light')
  })

  it('toggle flips and saves', () => {
    expect(getTheme()).toBe('light')
    toggleTheme()
    expect(getTheme()).toBe('dark')
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark')
  })

  it('choices are kept per member once the member is known', () => {
    getTheme()
    bindThemeMember('member-a')
    setTheme('dark')
    expect(window.localStorage.getItem(`${THEME_STORAGE_KEY}:member-a`)).toBe('dark')

    resetThemeForTests()
    window.localStorage.setItem(THEME_STORAGE_KEY, 'dark')
    window.localStorage.setItem(`${THEME_STORAGE_KEY}:member-b`, 'light')
    expect(getTheme()).toBe('dark')
    bindThemeMember('member-b')
    expect(getTheme()).toBe('light')
  })

  it('ignores values that are not a theme', () => {
    setTheme('purple')
    expect(getTheme()).toBe('light')
    window.localStorage.setItem(THEME_STORAGE_KEY, 'neon')
    resetThemeForTests()
    expect(getTheme()).toBe('light')
  })
})
