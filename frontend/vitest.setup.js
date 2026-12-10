import '@testing-library/jest-dom'
import { afterEach } from 'vitest'

// TW-1828 finish: Social's night / listing / shared-post views live in
// the URL (?night=, ?listing=, ?post=). jsdom keeps the URL between
// tests in a file, so reset it after each test to keep tests isolated.
afterEach(() => {
  if (typeof window !== 'undefined' && window.history) {
    window.history.replaceState({}, '', '/')
  }
})
