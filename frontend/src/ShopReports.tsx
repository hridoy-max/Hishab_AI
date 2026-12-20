import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError } from './auth'
import { formatPaisa, readLedgerResource, todayInDhaka } from './customers'
import { downloadEntries } from './reports'
import type { DailyReport, OutstandingReport } from './reports'
import './reports.css'

type Access = { token: string; onExpired: () => void }
type ReportTab = 'daily' | 'outstanding' | 'export'

const timestamps = new Intl.DateTimeFormat('bn-BD', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Dhaka', hourCycle: 'h23',
})
const number = new Intl.NumberFormat('bn-BD')
const tabs: { id: ReportTab; label: string }[] = [
  { id: 'daily', label: 'দৈনিক হিসাব' },
  { id: 'outstanding', label: 'বকেয়া' },
  { id: 'export', label: 'CSV' },
]

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : 'রিপোর্টটি পাওয়া যায়নি। আবার চেষ্টা করুন।'
}

function useReport<T>(
  { token, onExpired }: Access, path: string,
  allIntegers: boolean, merge?: (before: T, next: T) => T,
) {
  const [page, setPage] = useState<T>()
  const [job, setJob] = useState<{ cursor: string | null }>({ cursor: null })
  const [pending, setPending] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    void readLedgerResource<T>(token, path, job.cursor, controller.signal, allIntegers).then(report => {
      if (!controller.signal.aborted) {
        setPage(previous => job.cursor && previous && merge ? merge(previous, report) : report)
      }
    }).catch(failure => {
      if (controller.signal.aborted) return
      if (failure instanceof ApiError && failure.status === 401) onExpired()
      else {
        if (failure instanceof ApiError && ['REPORT_CHANGED', 'INVALID_CURSOR'].includes(failure.code ?? '')) setPage(undefined)
        setError(errorMessage(failure))
      }
    }).finally(() => {
      if (!controller.signal.aborted) setPending(false)
    })
    return () => controller.abort()
  }, [token, onExpired, path, job, allIntegers, merge])

  useEffect(() => {
    function refresh() {
      setPending(true)
      setError('')
      setPage(undefined)
      setJob({ cursor: null })
    }
    window.addEventListener('focus', refresh)
    window.addEventListener('online', refresh)
    return () => {
      window.removeEventListener('focus', refresh)
      window.removeEventListener('online', refresh)
    }
  }, [])

  function load(cursor: string | null = null) {
    if (pending) return
    setError('')
    setPending(true)
    if (!cursor) setPage(undefined)
    setJob({ cursor })
  }

  return { page, pending, error, load }
}

function ReferenceTime({ value }: { value: string }) {
  return <p className="hint report-reference">হিসাব দেখা হয়েছে <time dateTime={value}>{timestamps.format(new Date(value))}</time> (ঢাকা)</p>
}

function ReportState({ pending, error, onRetry }: { pending: boolean; error: string; onRetry: () => void }) {
  return (
    <>
      {pending && <p role="status">রিপোর্ট লোড হচ্ছে…</p>}
      {error && <>
        <p className="error" role="alert">{error}</p>
        <button className="secondary" type="button" onClick={onRetry}>আবার লোড করুন</button>
      </>}
    </>
  )
}

function Money({ value }: { value: bigint | null }) {
  return value === null ? <span className="report-missing">তথ্য নেই</span> : <span className="ledger-money">{formatPaisa(value)}</span>
}

const openingLabels = { open: 'দোকান খোলা', closed: 'দোকান বন্ধ', unknown: 'দোকানের অবস্থা অজানা' }
const recordingLabels = { complete: 'হিসাব সম্পূর্ণ', incomplete: 'হিসাব অসম্পূর্ণ', unknown: 'হিসাবের অবস্থা অজানা', not_applicable: 'হিসাব প্রযোজ্য নয়' }

function DailyFigures({ access, date }: { access: Access; date: string }) {
  const { page, pending, error, load } = useReport<DailyReport>(access, date ? '/reports/daily?date=' + encodeURIComponent(date) : '/reports/daily', true)
  return (
    <div aria-busy={pending}>
      <ReportState pending={pending} error={error} onRetry={() => load()} />
      {page && <>
        <div className="report-context">
          <strong>{page.date.replace(/d/g, digit => '০১২৩৪৫৬৭৮৯'[Number(digit)])}</strong>
          <span>{openingLabels[page.coverage.open_status]} · {recordingLabels[page.coverage.recording_status]}</span>
        </div>
        <dl className="report-figures">
          <div><dt>নথিভুক্ত মোট বিক্রি</dt><dd><Money value={page.recorded_sales_paisa} /></dd></div>
          <div><dt>নতুন বাকি</dt><dd><Money value={page.recorded_new_due_paisa} /></dd></div>
          <div><dt>বাকি আদায়</dt><dd><Money value={page.totals_by_kind_paisa.collection} /></dd></div>
          <div><dt>খরচ</dt><dd><Money value={page.totals_by_kind_paisa.expense} /></dd></div>
        </dl>
        <dl className="report-breakdown">
          <div><dt>নথিভুক্ত নগদ বিক্রি</dt><dd><Money value={page.recorded_cash_sales_paisa} /></dd></div>
          <div><dt>শুরুর বাকি</dt><dd><Money value={page.totals_by_kind_paisa.opening} /></dd></div>
          <div><dt>বাকি মওকুফ</dt><dd><Money value={page.recorded_writeoffs_paisa} /></dd></div>
          <div><dt>পরে করা সংশোধন</dt><dd>{number.format(page.later_revision_count)}</dd></div>
          {page.mode === 'itemized' && <>
            <div><dt>পণ্যভিত্তিক বিক্রির সংখ্যা</dt><dd>{number.format(page.itemized_sale_count)}</dd></div>
            <div><dt>পণ্যভিত্তিক বিক্রিতে প্রাপ্ত টাকা</dt><dd><Money value={page.itemized_tender_paisa} /></dd></div>
            <div><dt>বিক্রির ফেরত</dt><dd><Money value={page.sales_refunded_paisa} /></dd></div>
            <div><dt>বিক্রীত পণ্যের খরচ</dt><dd><Money value={page.cost_of_goods_paisa} /></dd></div>
            {page.cost_of_goods_paisa === null && page.known_cost_of_goods_paisa !== null && (
              <div><dt>জানা পণ্য খরচ</dt><dd><Money value={page.known_cost_of_goods_paisa} /></dd></div>
            )}
            <div><dt>ক্ষতিগ্রস্ত ফেরতের ক্ষতি</dt><dd><Money value={page.damaged_return_loss_paisa} /></dd></div>
            {page.damaged_return_loss_paisa === null && (
              <div><dt>জানা ফেরত ক্ষতি</dt><dd><Money value={page.known_damaged_return_loss_paisa} /></dd></div>
            )}
          </>}
        </dl>
        <ReferenceTime value={page.as_of} />
      </>}
    </div>
  )
}

function Daily({ access }: { access: Access }) {
  const [date, setDate] = useState('')
  const [revision, setRevision] = useState(0)
  return (
    <section className="ledger-panel" aria-labelledby="daily-title">
      <div className="report-heading">
        <h2 id="daily-title">দৈনিক হিসাব</h2>
        <form key={date} className="report-fields" onSubmit={event => {
          event.preventDefault()
          setDate(String(new FormData(event.currentTarget).get('date') ?? ''))
          setRevision(value => value + 1)
        }}>
          <div><label htmlFor="report-date">হিসাবের তারিখ (ঢাকা)</label>
            <input id="report-date" type="date" name="date" defaultValue={date || todayInDhaka()} required /></div>
          <button className="secondary">দেখুন</button>
          {date && <button className="secondary" type="button" onClick={() => setDate('')}>আজ</button>}
        </form>
      </div>
      <DailyFigures key={date + ':' + revision} access={access} date={date} />
    </section>
  )
}

function appendOutstanding(previous: OutstandingReport, next: OutstandingReport): OutstandingReport {
  return { ...next, items: [...previous.items, ...next.items] }
}

function Outstanding({ access, onCustomer }: { access: Access; onCustomer: (id: string, archived: boolean) => void }) {
  const { page, pending, error, load } = useReport<OutstandingReport>(access, '/reports/outstanding', false, appendOutstanding)
  return (
    <section className="ledger-panel" aria-labelledby="outstanding-title" aria-busy={pending}>
      <div className="report-heading"><h2 id="outstanding-title">গ্রাহকদের বকেয়া</h2></div>
      {page && <>
        <dl className="report-figures outstanding-figures">
          <div><dt>সব গ্রাহকের মোট বকেয়া</dt><dd><Money value={page.total_outstanding_paisa} /></dd></div>
          <div><dt>বকেয়া আছে এমন গ্রাহক</dt><dd>{number.format(page.customer_count)}</dd></div>
        </dl>
        {page.items.length === 0 && <p className="ledger-empty">কোনো গ্রাহকের বকেয়া নেই।</p>}
        <ul className="customer-list report-customers">
          {page.items.map(customer => (
            <li key={customer.id}>
              <button type="button" onClick={() => onCustomer(customer.id, customer.archived)}>
                <span><strong>{customer.name}</strong>{customer.phone_last4 && <small>ফোনের শেষ ৪ সংখ্যা · {customer.phone_last4}</small>}</span>
                <Money value={customer.balance_paisa} />
              </button>
            </li>
          ))}
        </ul>
        {!error && page.next_cursor && <button className="secondary report-more" type="button" disabled={pending}
          onClick={() => load(page.next_cursor)}>আরও বকেয়া দেখুন</button>}
        <ReferenceTime value={page.as_of} />
      </>}
      <ReportState pending={pending} error={error} onRetry={() => load()} />
    </section>
  )
}

function Export({ access }: { access: Access }) {
  const running = useRef<AbortController>(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  useEffect(() => () => running.current?.abort(), [])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (running.current) return
    const fields = new FormData(event.currentTarget)
    const from = String(fields.get('from') ?? '')
    const to = String(fields.get('to') ?? '')
    const span = (Date.parse(to) - Date.parse(from)) / 86_400_000
    setError('')
    setNotice('')
    if (!Number.isFinite(span) || span < 0 || span >= 31) {
      setError('শুরুর ও শেষের তারিখসহ সর্বোচ্চ ৩১ দিন বাছুন।')
      return
    }
    const controller = new AbortController()
    running.current = controller
    setPending(true)
    try {
      await downloadEntries(access.token, from, to, controller.signal)
      if (!controller.signal.aborted) setNotice('CSV ডাউনলোড শুরু হয়েছে।')
    } catch (failure) {
      if (controller.signal.aborted) return
      if (failure instanceof ApiError && failure.status === 401) access.onExpired()
      else setError(errorMessage(failure))
    } finally {
      running.current = null
      if (!controller.signal.aborted) setPending(false)
    }
  }

  return (
    <section className="ledger-panel" aria-labelledby="export-title">
      <h2 id="export-title">লেনদেনের CSV</h2>
      <p className="hint">ঢাকার তারিখ অনুযায়ী একবারে সর্বোচ্চ ৩১ দিনের লেনদেন ডাউনলোড করুন।</p>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      <form onSubmit={submit}>
        <fieldset className="report-fields" disabled={pending}>
          <div><label htmlFor="export-from">শুরুর তারিখ</label><input id="export-from" name="from" type="date" defaultValue={todayInDhaka()} required /></div>
          <div><label htmlFor="export-to">শেষের তারিখ</label><input id="export-to" name="to" type="date" defaultValue={todayInDhaka()} required /></div>
          <button className="primary">{pending ? 'ডাউনলোড হচ্ছে…' : 'CSV ডাউনলোড করুন'}</button>
        </fieldset>
      </form>
    </section>
  )
}

export default function ShopReports({ token, onExpired, onCustomer }: Access & {
  onCustomer: (id: string, archived: boolean) => void
}) {
  const [tab, setTab] = useState<ReportTab>('daily')
  const access = { token, onExpired }
  return (
    <>
      <div className="report-tabs" role="group" aria-label="রিপোর্টের ধরন">
        {tabs.map(({ id, label }) => <button key={id} type="button" className="secondary"
          aria-pressed={tab === id} onClick={() => setTab(id)}>{label}</button>)}
      </div>
      {tab === 'daily' && <Daily access={access} />}
      {tab === 'outstanding' && <Outstanding access={access} onCustomer={onCustomer} />}
      {tab === 'export' && <Export access={access} />}
    </>
  )
}
