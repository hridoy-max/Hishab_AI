import { ApiError, request } from './auth'
import { jsonWithInteger } from './catalog'
import { parseAmounts, readLedgerResource } from './customers'

export interface OrderItem {
  product_id: string
  unit_version: number
  unit: string
  quantity: string
  estimated_cost_paisa: bigint | null
}

export interface OrderLine extends OrderItem {
  id: string
  base_quantity: string
  remaining_base_quantity: string
}

export interface Order {
  id: string
  supplier_id: string
  expected_receipt_date: string | null
  version: number
  status: 'open' | 'partially_received' | 'received'
  items: OrderLine[]
}

export interface OrderSummary extends Omit<Order, 'items'> {
  supplier_name: string
  created_at: string
}

export interface ReceiveItem {
  order_line_id: string | null
  invoice_line: string | null
  quantity: string | null
  cost_paisa: bigint | null
  confirmed: boolean
  invoice_line_complete: boolean
  review_id: string | null
  description: string | null
}

export interface PendingLine {
  review_id: string
  reason: string
  candidate: ReceiveItem
}

export interface OpenReview extends PendingLine {
  invoice_ref: string | null
}

export interface OrderDetail extends Order {
  supplier_name: string
  product_names: Record<string, string>
  pending_reviews: OpenReview[]
  next_review_cursor: string | null
  latest_receipt: {
    receipt_id: string
    invoice_ref: string | null
    business_date: string
    posted_line_count: number
    receipt_cost_paisa: bigint
  } | null
  as_of: string
}

export interface Receipt {
  receipt_id: string
  order: Order
  invoice_ref: string | null
  business_date: string
  posted_lines: {
    movement_id: string; order_line_id: string; invoice_line: string; base_quantity: string; cost_paisa: bigint
  }[]
  pending_lines: PendingLine[]
  receipt_payable_paisa: bigint
  supplier_payable_paisa: bigint
}

type Draft = { key: string; body: string } & (
  { kind: 'order' } | { kind: 'receive'; orderId: string }
)

export function purchaseDraftKey(scope: string) {
  return 'hishabai:purchase:' + scope
}

export function getPurchaseDraft(storageKey: string): Draft | undefined {
  try {
    const value = JSON.parse(sessionStorage.getItem(storageKey) ?? 'null')
    if (typeof value?.key === 'string' && typeof value.body === 'string'
      && (value.kind === 'order' || (value.kind === 'receive' && typeof value.orderId === 'string'))) return value
  } catch {
    // Check storage again before sending a write.
  }
}

export function readPurchaseOrder(token: string, id: string, cursor: string | null, signal: AbortSignal) {
  const path = '/purchases/' + encodeURIComponent(id)
  return readLedgerResource<OrderDetail>(
    token, cursor ? path + '?review_cursor=' + encodeURIComponent(cursor) : path, null, signal,
  )
}

function withItems(header: object, items: string[]) {
  return JSON.stringify(header).slice(0, -1) + ',"items":[' + items.join(',') + ']}'
}

export function orderDraft(supplier: string, expectedDate: string, items: OrderItem[]): Draft {
  const json = items.map(({ estimated_cost_paisa: cost, ...item }) => jsonWithInteger(item, 'estimated_cost_paisa', cost))
  return {
    kind: 'order', key: crypto.randomUUID(),
    body: withItems({ supplier_id: supplier, expected_receipt_date: expectedDate || null }, json),
  }
}

export function receiptDraft(order: Order, date: string, invoice: string, reconciled: boolean, items: ReceiveItem[]): Draft {
  const json = items.map(({ cost_paisa: cost, ...item }) => jsonWithInteger(item, 'cost_paisa', cost))
  return {
    kind: 'receive', key: crypto.randomUUID(), orderId: order.id,
    body: withItems({
      expected_version: order.version, expected_business_date: date, invoice_ref: invoice || null,
      charges_reconciled: reconciled,
    }, json),
  }
}

export async function submitPurchase(token: string, storageKey: string, draft: Draft) {
  sessionStorage.setItem(storageKey, JSON.stringify(draft))
  const path = draft.kind === 'order' ? '/purchases' : '/purchases/' + encodeURIComponent(draft.orderId) + '/receive'
  try {
    const response = await request(path, {
      method: 'POST',
      headers: {
        Authorization: 'Bearer ' + token, 'Content-Type': 'application/json', 'Idempotency-Key': draft.key,
      },
      body: draft.body,
    })
    const json = await response.text()
    const saved = draft.kind === 'order'
      ? { kind: draft.kind, order: parseAmounts<Order>(json) }
      : { kind: draft.kind, receipt: parseAmounts<Receipt>(json) }
    sessionStorage.removeItem(storageKey)
    return saved
  } catch (failure) {
    if (failure instanceof ApiError && failure.code
      && [404, 409, 422].includes(failure.status) && failure.code !== 'KEY_REUSED') {
      sessionStorage.removeItem(storageKey)
    }
    throw failure
  }
}
