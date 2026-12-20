import { ApiError, request } from './auth'
import { normalizeDigits, parseAmounts } from './customers'

export type CatalogKind = 'products' | 'suppliers'

export interface ProductUnit {
  name: string
  base_quantity: string
  confirmed: true
}

export interface ProductFields {
  name: string
  base_unit: string
  precision: number
  units: ProductUnit[]
  sku: string | null
  barcode: string | null
  selling_price_paisa: bigint | null
}

export interface Product extends ProductFields {
  id: string
  archived: boolean
  version: number
  unit_version: number
}

export interface SupplierFields {
  name: string
  label: string | null
  phone: string | null
  terms: string | null
  lead_time_days: number | null
}

export interface Supplier extends SupplierFields {
  id: string
}

const maxInteger = 9_223_372_036_854_775_807n

export function priceToPaisa(input: string) {
  const parts = /^(\d{1,17})(?:\.(\d{1,2}))?$/.exec(normalizeDigits(input).trim())
  if (!parts) return undefined
  const value = BigInt(parts[1]) * 100n + BigInt((parts[2] ?? '').padEnd(2, '0'))
  return value <= maxInteger ? value : undefined
}

export function unitQuantity(input: string, precision: number) {
  const parts = /^(\d{1,16})(?:\.(\d{1,3}))?$/.exec(normalizeDigits(input).trim())
  if (!parts) return undefined
  const fraction = parts[2] ?? ''
  const milli = BigInt(parts[1]) * 1000n + BigInt(fraction.padEnd(3, '0'))
  if (milli <= 0n || milli > maxInteger || milli % 10n ** BigInt(3 - precision) !== 0n) return undefined
  const normalizedFraction = fraction.replace(/0+$/, '')
  return BigInt(parts[1]).toString() + (normalizedFraction ? '.' + normalizedFraction : '')
}

export function priceInput(paisa: bigint | null) {
  return paisa === null ? '' : String(paisa / 100n) + '.' + String(paisa % 100n).padStart(2, '0')
}

export function jsonWithInteger(fields: object, key: string, value: bigint | null | undefined) {
  const json = JSON.stringify(fields)
  if (value === undefined) return json
  return json.slice(0, -1) + (Object.keys(fields).length ? ',' : '') + JSON.stringify(key) + ':' + String(value) + '}'
}

function productJson(fields: Partial<ProductFields & { archived: boolean }>) {
  const { selling_price_paisa: price, ...other } = fields
  // Keep an exact JSON integer through the full signed-64-bit price range.
  return jsonWithInteger(other, 'selling_price_paisa', price)
}

export async function readProduct(token: string, id: string, signal: AbortSignal): Promise<Product> {
  const response = await request('/products/' + encodeURIComponent(id), {
    headers: { Authorization: 'Bearer ' + token }, signal,
  })
  return parseAmounts(await response.text())
}

export function createProduct(token: string, scope: string, fields: ProductFields) {
  return createMaster<Product>(token, scope, 'products', productJson(fields))
}

export function createSupplier(token: string, scope: string, fields: SupplierFields) {
  return createMaster<Supplier>(token, scope, 'suppliers', JSON.stringify(fields))
}

export async function updateProduct(token: string, current: Product, changes: Partial<ProductFields & { archived: boolean }>): Promise<Product> {
  const response = await request('/products/' + encodeURIComponent(current.id), {
    method: 'PATCH',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    body: '{"expected_version":' + JSON.stringify(current.version) + ',"changed_fields":' + productJson(changes) + '}',
  })
  return parseAmounts(await response.text())
}

function storageKey(scope: string, kind: CatalogKind) {
  return 'hishabai:catalog:' + scope + ':' + kind
}

export function createPending(scope: string, kind: CatalogKind) {
  try {
    return Boolean(sessionStorage.getItem(storageKey(scope, kind)))
  } catch {
    return false
  }
}

async function createMaster<T>(token: string, scope: string, kind: CatalogKind, body: string): Promise<T> {
  const draftKey = storageKey(scope, kind)
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(body))
  const fingerprint = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('')
  let draft: { key: string; fingerprint: string }
  try {
    const previous = sessionStorage.getItem(draftKey)
    draft = previous ? JSON.parse(previous) : { key: crypto.randomUUID(), fingerprint }
    if (draft.fingerprint === fingerprint) sessionStorage.setItem(draftKey, JSON.stringify(draft))
  } catch {
    throw new Error('পুনরায় পাঠানোর তথ্য রাখা যায়নি। রেকর্ডটি পাঠানো হয়নি।')
  }
  if (draft.fingerprint !== fingerprint) {
    throw new Error('আগের রেকর্ড সংরক্ষণ হয়েছে কি না জানা যায়নি। একই তথ্য দিয়ে আবার পাঠান।')
  }
  try {
    const response = await request('/' + kind, {
      method: 'POST',
      headers: {
        Authorization: 'Bearer ' + token, 'Content-Type': 'application/json', 'Idempotency-Key': draft.key,
      },
      body,
    })
    const result: T = parseAmounts(await response.text())
    sessionStorage.removeItem(draftKey)
    return result
  } catch (failure) {
    if (failure instanceof ApiError && failure.code && [409, 422].includes(failure.status) && failure.code !== 'KEY_REUSED') {
      sessionStorage.removeItem(draftKey)
    }
    throw failure
  }
}
