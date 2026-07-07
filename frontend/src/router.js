import { useEffect, useState } from 'react'

/** Minimal hash router: '#/exceptions/EXC-1' -> ['exceptions', 'EXC-1'].
 * Refresh, browser back/forward, and sharing deep links all work. */
export function useHashRoute() {
  const [hash, setHash] = useState(window.location.hash)
  useEffect(() => {
    const onChange = () => setHash(window.location.hash)
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return hash.replace(/^#\/?/, '').split('/').filter(Boolean).map(decodeURIComponent)
}

export function navigate(...parts) {
  window.location.hash = '/' + parts.map(encodeURIComponent).join('/')
}

export const openException = (id) => navigate('exceptions', id)
