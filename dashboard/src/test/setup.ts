import '@testing-library/jest-dom/vitest'

import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

// jsdom has no scrollTo; the router restores the scroll position on every navigation.
window.scrollTo = () => undefined

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})
