import { useEffect, useState } from 'react'
import { ApiError } from './auth'
import { readLedgerResource } from './customers'
import type { Page } from './customers'

interface Access { token: string; onExpired: () => void }

type PageItem = { id: string } | { product_id: string } | { line_id: string }

function itemId(item: PageItem) {
  if ('id' in item) return item.id
  return 'line_id' in item ? item.line_id : item.product_id
}

export function useLedgerPages<T extends Page<PageItem>>({ token, onExpired }: Access, path: string) {
  const [page, setPage] = useState<T>()
  const [query, setQuery] = useState<{ cursor: string | null }>({ cursor: null })
  const [pending, setPending] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    void readLedgerResource<T>(token, path, query.cursor, controller.signal).then(next => {
      if (controller.signal.aborted) return
      setPage(previous => {
        if (!query.cursor || !previous) return next
        const seen = new Set(previous.items.map(itemId))
        return { ...next, items: [...previous.items, ...next.items.filter(item => !seen.has(itemId(item)))] }
      })
    }).catch(failure => {
      if (controller.signal.aborted) return
      if (failure instanceof ApiError && failure.status === 401) onExpired()
      else setError(message(failure))
    }).finally(() => {
      if (!controller.signal.aborted) setPending(false)
    })
    return () => controller.abort()
  }, [token, path, query, onExpired])

  function load(cursor: string | null) {
    if (pending) return
    setPending(true)
    setError('')
    setQuery({ cursor })
  }

  return { page, pending, error, load }
}

export function message(error: unknown) {
  return error instanceof Error ? error.message : 'অনুরোধটি সম্পন্ন হয়নি। আবার চেষ্টা করুন।'
}
