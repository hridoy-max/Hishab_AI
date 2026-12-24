import { ApiError, request } from './auth'
import { parseAmounts, readLedgerResource } from './customers'
import type { PaymentMethod } from './supplierPayments'

export interface Invoice {
  id: string
  business_date: string
  version: number
  total_paisa: bigint
  effective_total_paisa: bigint
  paid_paisa: bigint
  remaining_due_paisa: bigint
  items: {
    id: string; product_id: string; quantity: string; unit: string
    base_unit_price_paisa: bigint; effective_net_paisa: bigint; remaining_returnable_quantity: string
  }[]
  changes: { id: string; kind: 'return' | 'adjustment'; reason: string; business_date: string;
    revenue_delta_paisa: bigint; tender_delta_paisa: bigint; due_delta_paisa: bigint }[]
  payment_split: { method: PaymentMethod; amount_paisa: bigint }[]
}

export interface SalesDraft { path: string; key: string; body: string }
export const paymentMethods = { cash: 'নগদ টাকা', bkash: 'বিকাশ', nagad: 'নগদ (Nagad)', bank: 'ব্যাংক' } as const
export const invoiceIdPattern = /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i

export function readSalesDraft(scope: string): SalesDraft | undefined {
  try {
    const draft = JSON.parse(sessionStorage.getItem(scope) ?? 'null')
    if (typeof draft?.key !== 'string' || typeof draft.body !== 'string' || typeof draft.path !== 'string') return
    if (['/sales', '/shop/sales-mode/activate'].includes(draft.path) ||
      /^\/sales\/[\da-f-]+\/(returns|adjustments)$/i.test(draft.path)) return draft
  } catch {
    // Storage is checked before sending a write.
  }
}

export async function submitSaleOperation(token: string, scope: string, draft: SalesDraft) {
  try {
    sessionStorage.setItem(scope, JSON.stringify(draft))
  } catch {
    throw new Error('পুনরায় পাঠানোর তথ্য রাখা যায়নি। অনুরোধ পাঠানো হয়নি।')
  }
  try {
    const result = await request(draft.path, {
      method: 'POST', body: draft.body,
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json', 'Idempotency-Key': draft.key },
    })
    const data = parseAmounts<Invoice | { sale: Invoice } | { effective_business_date: string }>(await result.text())
    sessionStorage.removeItem(scope)
    if ('sale' in data) return { invoice: data.sale }
    if ('id' in data) return { invoice: data }
    return { effectiveDate: data.effective_business_date }
  } catch (error) {
    if (error instanceof ApiError && error.code && [404, 409, 422].includes(error.status) && error.code !== 'KEY_REUSED') {
      sessionStorage.removeItem(scope)
    }
    throw error
  }
}

export function readInvoice(token: string, id: string, signal: AbortSignal) {
  return readLedgerResource<Invoice>(token, '/sales/' + encodeURIComponent(id), null, signal)
}
