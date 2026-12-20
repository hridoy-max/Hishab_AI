import { request } from './auth'
import type { Customer, Page } from './customers'

type EntryKind = 'opening' | 'credit_sale' | 'collection' | 'debit_adjustment' | 'credit_adjustment' | 'cash_sales' | 'expense'

export interface DailyReport {
  date: string
  mode: 'legacy' | 'itemized'
  totals_by_kind_paisa: Record<EntryKind, bigint>
  recorded_cash_sales_paisa: bigint | null
  recorded_sales_paisa: bigint | null
  recorded_new_due_paisa: bigint
  recorded_writeoffs_paisa: bigint
  coverage: {
    open_status: 'open' | 'closed' | 'unknown'
    recording_status: 'complete' | 'incomplete' | 'unknown' | 'not_applicable'
  }
  itemized_sale_count: bigint
  itemized_tender_paisa: bigint
  cost_of_goods_paisa: bigint | null
  known_cost_of_goods_paisa: bigint | null
  sales_refunded_paisa: bigint
  damaged_return_loss_paisa: bigint | null
  known_damaged_return_loss_paisa: bigint
  later_revision_count: bigint
  as_of: string
}

export interface OutstandingReport extends Page<Customer> {
  total_outstanding_paisa: bigint
  customer_count: number
}

export async function downloadEntries(token: string, from: string, to: string, signal: AbortSignal) {
  const params = new URLSearchParams({ date_from: from, date_to: to })
  const response = await request('/exports/entries.csv?' + params, {
    headers: { Authorization: 'Bearer ' + token },
    signal,
  })
  if (!response.headers.get('content-type')?.startsWith('text/csv')) {
    throw new Error('সার্ভার CSV ফাইল ফেরত দেয়নি।')
  }
  const blob = await response.blob()
  if (signal.aborted) return
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = 'entries-' + from + '-' + to + '.csv'
  document.body.append(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000)
}
