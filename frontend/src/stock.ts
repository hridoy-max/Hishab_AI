import { useRef, useState } from 'react'
import { ApiError, request } from './auth'
import { parseAmounts } from './customers'
import { message } from './useLedgerPages'

export interface StockItem {
  product_id: string
  name: string
  base_unit: string
  unit_version: number
  stock_version: number
  archived: boolean
  sellable_quantity: string
  known_cost_quantity: string
  unknown_cost_quantity: string
  carrying_value_paisa: bigint | null
  known_carrying_value_paisa: bigint
  open_order_quantity: string
}

export interface StockMovement {
  source_id: string
  line_id: string
  kind: 'purchase_receipt' | 'sale' | 'sale_return' | 'damaged_return' | 'supplier_return' | 'opening' | 'count' | 'damage'
  business_date: string
  quantity_delta: string
  known_value_delta_paisa: bigint
  unknown_cost_quantity_delta: string
  reason: string | null
}

interface Draft { key: string; body: string }

function readDraft(scope: string): Draft | undefined {
  try {
    const value = JSON.parse(sessionStorage.getItem(scope) ?? 'null')
    if (typeof value?.body === 'string' && typeof value.key === 'string') return value
  } catch {
    // Storage availability is checked before submitting.
  }
}

export function useStockWrite<T>({ token, scope, path, onExpired, onBusy, onSaved, onConflict }: {
  token: string; scope: string; path: string; onExpired: () => void; onBusy: (busy: boolean) => void
  onSaved: (result: T) => void; onConflict: () => void
}) {
  const [draft, setDraft] = useState(() => readDraft(scope))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const guard = useRef(false)

  async function send(next: Draft) {
    if (guard.current) return
    guard.current = true
    setBusy(true)
    setError('')
    onBusy(true)
    try {
      try { sessionStorage.setItem(scope, JSON.stringify(next)) } catch {
        throw new Error('আবার পাঠানোর তথ্য রাখা যায়নি। অনুরোধ পাঠানো হয়নি।')
      }
      const response = await request(path, {
        method: 'POST', body: next.body,
        headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json', 'Idempotency-Key': next.key },
      })
      const result = parseAmounts<T>(await response.text())
      sessionStorage.removeItem(scope)
      setDraft(undefined)
      onSaved(result)
    } catch (failure) {
      if (failure instanceof ApiError) {
        if (failure.status === 401) onExpired()
        if (failure.code && [404, 409, 422].includes(failure.status) && failure.code !== 'KEY_REUSED') {
          sessionStorage.removeItem(scope)
        }
        if (failure.code === 'VERSION_CONFLICT') onConflict()
      }
      setDraft(readDraft(scope))
      setError(message(failure))
    } finally {
      guard.current = false
      setBusy(false)
      onBusy(false)
    }
  }

  return { draft, busy, error,
    submit: (body: string) => { if (!draft) void send({ body, key: crypto.randomUUID() }) },
    retry: () => { if (draft) void send(draft) },
  }
}
