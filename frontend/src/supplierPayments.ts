import { ApiError, request } from './auth'
import { jsonWithInteger } from './catalog'
import type { Page } from './customers'

export type PaymentMethod = 'cash' | 'bkash' | 'nagad' | 'bank'

export interface SupplierTransaction {
  id: string
  kind: 'receipt' | 'payment' | 'return'
  amount_paisa: bigint
  remaining_paisa: bigint | null
  invoice_ref: string | null
  method: PaymentMethod | null
  business_date: string
  version: number | null
}

export interface SupplierLedgerPage extends Page<SupplierTransaction> {
  payable_paisa: bigint
}

export interface PaymentDraft { body: string; key: string; date: string }

export function readPaymentDraft(scope: string): PaymentDraft | undefined {
  try {
    const value = JSON.parse(sessionStorage.getItem(scope) ?? 'null')
    if (typeof value?.body === 'string' && typeof value.key === 'string' && typeof value.date === 'string') return value
  } catch {
    // Storage is checked before sending payment.
  }
}

export function paymentDraft(supplier: string, amount: bigint, method: PaymentMethod, date: string,
  allocations: { receipt_id: string; amount_paisa: bigint }[]): PaymentDraft {
  const header = jsonWithInteger({ supplier_id: supplier, method, expected_business_date: date }, 'amount_paisa', amount)
  const lines = allocations.map(line => jsonWithInteger({ receipt_id: line.receipt_id }, 'amount_paisa', line.amount_paisa))
  return { key: crypto.randomUUID(), date, body: header.slice(0, -1) + ',"allocations":[' + lines.join(',') + ']}' }
}

export async function submitSupplierPayment(token: string, scope: string, draft: PaymentDraft) {
  try {
    sessionStorage.setItem(scope, JSON.stringify(draft))
  } catch {
    throw new Error('পুনরায় পাঠানোর তথ্য রাখা যায়নি। পেমেন্ট পাঠানো হয়নি।')
  }
  try {
    await request('/supplier-payments', {
      method: 'POST',
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json', 'Idempotency-Key': draft.key },
      body: draft.body,
    })
    sessionStorage.removeItem(scope)
  } catch (failure) {
    if (failure instanceof ApiError && failure.code && ['AMOUNT_EXCEEDS_PAYABLE', 'BUSINESS_DATE_CHANGED', 'INVALID_INPUT', 'NOT_FOUND'].includes(failure.code)) {
      sessionStorage.removeItem(scope)
    }
    throw failure
  }
}
