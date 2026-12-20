import { request } from './auth'

export interface Page<T> {
  items: T[]
  next_cursor: string | null
  as_of: string
}

export interface Customer {
  id: string
  name: string
  phone_last4: string | null
  label: string | null
  archived: boolean
  balance_paisa: bigint
}

export interface Entry {
  id: string
  kind: string
  business_date: string
  amount_paisa: bigint
  note: string | null
  version: number
  voided: boolean
}

export interface LedgerPage extends Page<Entry> {
  customer: Customer
  balance_paisa: bigint
}

export interface NewCustomer {
  name: string
  phone?: string
  opening_due_paisa?: number
  expected_business_date?: string
}

export type PostingKind = 'credit_sale' | 'collection'

export interface CustomerEntry {
  kind: PostingKind
  customer_id: string
  amount_paisa: number
  expected_business_date: string
  note: string | null
}

export async function readCustomerPage<T>(token: string, path: string, cursor: string | null, signal: AbortSignal): Promise<T> {
  const url = new URL(path, location.origin)
  if (cursor) url.searchParams.set('cursor', cursor)
  const response = await request(url.pathname + url.search, {
    headers: { Authorization: 'Bearer ' + token },
    signal,
  })
  return parseAmounts(await response.text())
}

export async function addCustomer(token: string, customer: NewCustomer, key: string): Promise<Customer> {
  const response = await request('/customers', {
    method: 'POST',
    headers: {
      Authorization: 'Bearer ' + token,
      'Content-Type': 'application/json',
      'Idempotency-Key': key,
    },
    body: JSON.stringify(customer),
  })
  return parseAmounts(await response.text())
}

export async function postCustomerEntry(token: string, entry: CustomerEntry, key: string) {
  await request('/entries', {
    method: 'POST',
    headers: {
      Authorization: 'Bearer ' + token,
      'Content-Type': 'application/json',
      'Idempotency-Key': key,
    },
    body: JSON.stringify(entry),
  })
}

export function parseAmounts<T>(json: string): T {
  return JSON.parse(json, (key: string, value: unknown, context?: { source?: string }) => {
    if (!['balance_paisa', 'amount_paisa', 'original_amount_paisa', 'before_paisa', 'after_paisa'].includes(key)) return value
    if (context?.source && /^-?\d+$/.test(context.source)) return BigInt(context.source)
    if (typeof value === 'number' && Number.isSafeInteger(value)) return BigInt(value)
    throw new Error('এই ব্রাউজারে টাকার অঙ্কটি নির্ভুলভাবে দেখানো যাচ্ছে না।')
  })
}

const banglaInteger = new Intl.NumberFormat('bn-BD')
const banglaFraction = new Intl.NumberFormat('bn-BD', { minimumIntegerDigits: 2, useGrouping: false })
const dhakaDate = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Dhaka', year: 'numeric', month: '2-digit', day: '2-digit',
})

export function formatPaisa(paisa: bigint) {
  const magnitude = paisa < 0n ? -paisa : paisa
  const sign = paisa < 0n ? '−' : ''
  return sign + '৳' + banglaInteger.format(magnitude / 100n) + '.' + banglaFraction.format(magnitude % 100n)
}

export function todayInDhaka() {
  const parts = dhakaDate.formatToParts()
  return ['year', 'month', 'day'].map(type => parts.find(part => part.type === type)?.value).join('-')
}

export function normalizeDigits(value: string) {
  return value.replace(/[০-৯]/g, digit => String(digit.charCodeAt(0) - '০'.charCodeAt(0)))
}

export function parsePaisa(value: string) {
  const text = normalizeDigits(value).trim()
  if (!text) return 0
  const parts = /^(\d{1,7})(?:\.(\d{1,2}))?$/.exec(text)
  if (!parts) return null
  const paisa = Number(parts[1]) * 100 + Number((parts[2] ?? '').padEnd(2, '0'))
  return paisa <= 100_000_000 ? paisa : null
}
