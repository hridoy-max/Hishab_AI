import { useEffect, useRef, useState } from 'react'
import { ApiError } from './auth'
import type { Supplier } from './catalog'
import { formatPaisa, todayInDhaka } from './customers'
import type { Page } from './customers'
import { OrderForm, ReceiveForm } from './PurchaseForms'
import { getPurchaseDraft, orderDraft, purchaseDraftKey, readPurchaseOrder, receiptDraft, submitPurchase } from './purchases'
import type { OpenReview, OrderDetail, OrderItem, OrderSummary, Receipt, ReceiveItem } from './purchases'
import { message, useLedgerPages } from './useLedgerPages'
import './purchases.css'

type Access = { token: string; onExpired: () => void }

const statuses = {
  open: 'গ্রহণ বাকি',
  partially_received: 'আংশিক গ্রহণ হয়েছে',
  received: 'সম্পূর্ণ গ্রহণ হয়েছে',
}

const orderDate = new Intl.DateTimeFormat('bn-BD', {
  dateStyle: 'medium', timeZone: 'Asia/Dhaka',
})

const reviewReasons: Record<string, string> = {
  UNMATCHED_ORDER_LINE: 'আদেশের সঙ্গে লাইন মেলেনি',
  UNCONFIRMED_LINE: 'পণ্য বা পরিমাণ নিশ্চিত করা হয়নি',
  INVOICE_REQUIRED: 'চালান নম্বর বা লাইনের নম্বর নেই',
  INVOICE_LINE_INCOMPLETE: 'চালানের লাইনের তথ্য অসম্পূর্ণ',
  CHARGES_UNRECONCILED: 'চালানের চার্জ মেলানো হয়নি',
  QUANTITY_OR_COST_REQUIRED: 'প্রাপ্ত পরিমাণ বা নিট খরচ দেওয়া হয়নি',
  QUANTITY_NOT_REPRESENTABLE: 'এই পরিমাণটি আদেশের এককের সঙ্গে মেলে না',
  QUANTITY_EXCEEDS_ORDER: 'প্রাপ্ত পরিমাণ আদেশের বাকি পরিমাণের চেয়ে বেশি',
}

function OrderList({ access, selected, busy, onOpen }: {
  access: Access; selected?: string; busy: boolean; onOpen: (id: string) => void
}) {
  const { page, pending, error, load } = useLedgerPages<Page<OrderSummary>>(access, '/purchases')
  return (
    <div aria-busy={pending}>
      {pending && <p role="status">ক্রয় আদেশ লোড হচ্ছে…</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {error && <button type="button" className="secondary" onClick={() => load(null)}>তালিকা আবার লোড করুন</button>}
      {page?.items.length === 0 && <p className="ledger-empty">কোনো ক্রয় আদেশ নেই।</p>}
      <ul className="customer-list">
        {page?.items.map(order => (
          <li key={order.id}>
            <button type="button" disabled={busy} aria-pressed={order.id === selected} onClick={() => onOpen(order.id)}>
              <span><strong>{order.supplier_name}</strong><small>
                <time dateTime={order.created_at}>{orderDate.format(new Date(order.created_at))}</time>
                {' · '}{order.id.slice(0, 8)}
              </small></span>
              <small>{statuses[order.status]}</small>
            </button>
          </li>
        ))}
      </ul>
      {!error && page?.next_cursor && <button type="button" className="secondary" disabled={pending}
        onClick={() => load(page.next_cursor)}>আরও আদেশ দেখুন</button>}
    </div>
  )
}

function RecordView({ order, confirmation, busy, onReceive, onReview, onMore, onRefresh }: {
  order: OrderDetail
  confirmation?: Receipt
  busy: boolean
  onReceive: () => void
  onReview: (review: OpenReview) => void
  onMore: () => void
  onRefresh: () => void
}) {
  const latest = order.latest_receipt
  const supplierDue = latest && confirmation?.receipt_id === latest.receipt_id
    ? confirmation.supplier_payable_paisa : undefined
  return (
    <>
      <div className="purchase-heading">
        <div><h2>{order.supplier_name}</h2><p className="hint">{statuses[order.status]}</p></div>
        <div className="posting-actions">
          <button className="secondary" type="button" disabled={busy} onClick={onRefresh}>সর্বশেষ তথ্য দেখুন</button>
          {order.status !== 'received' && <button className="primary" type="button" disabled={busy}
            onClick={onReceive}>পণ্য গ্রহণ করুন</button>}
        </div>
      </div>
      <p className="hint purchase-id">আদেশ নম্বর <span dir="ltr">{order.id}</span></p>
      {order.expected_receipt_date && <p className="hint">সম্ভাব্য পৌঁছানোর তারিখ <time dateTime={order.expected_receipt_date}>{order.expected_receipt_date}</time></p>}
      <ul className="purchase-lines">
        {order.items.map(line => (
          <li key={line.id}>
            <strong>{order.product_names[line.product_id] ?? line.product_id}</strong>
            <span>আদেশ {line.quantity} {line.unit}</span>
            <span>মূল এককে বাকি <strong>{line.remaining_base_quantity}</strong> / {line.base_quantity}</span>
            {line.estimated_cost_paisa !== null && <span>আনুমানিক খরচ {formatPaisa(line.estimated_cost_paisa)}</span>}
          </li>
        ))}
      </ul>
      {latest && <section className="purchase-receipt" aria-label="সর্বশেষ প্রাপ্তি">
        <h3>সর্বশেষ প্রাপ্তি{latest.invoice_ref ? ' · ' + latest.invoice_ref : ''}</h3>
        <dl className="catalog-data">
          <div><dt>গৃহীত লাইনের নিট খরচ</dt><dd>{formatPaisa(latest.receipt_cost_paisa)}</dd></div>
          <div><dt>গৃহীত লাইন</dt><dd>{new Intl.NumberFormat('bn-BD').format(latest.posted_line_count)}</dd></div>
          {supplierDue !== undefined && <div><dt>সংরক্ষণের সময় সরবরাহকারীর মোট পাওনা</dt><dd>{formatPaisa(supplierDue)}</dd></div>}
        </dl>
      </section>}
      {order.pending_reviews.length > 0 && <>
        <h3>যাচাই বাকি</h3>
        <ul className="purchase-lines">
          {order.pending_reviews.map(review => (
            <li key={review.review_id}>
              <strong>{review.candidate.invoice_line ? 'চালান লাইন ' + review.candidate.invoice_line : 'অসম্পূর্ণ চালান লাইন'}</strong>
              <span>{reviewReasons[review.reason] ?? review.reason}</span>
              <button type="button" className="secondary" disabled={busy} onClick={() => onReview(review)}>তথ্য ঠিক করুন</button>
            </li>
          ))}
        </ul>
        {order.next_review_cursor && <button type="button" className="secondary" disabled={busy}
          onClick={onMore}>আরও যাচাইয়ের লাইন</button>}
      </>}
    </>
  )
}

export default function ShopPurchases({ token, scope, onExpired, onBusy }: Access & {
  scope: string
  onBusy: (busy: boolean) => void
}) {
  const storageKey = purchaseDraftKey(scope)
  const [draft, setDraft] = useState(() => getPurchaseDraft(storageKey))
  const [listRevision, setListRevision] = useState(0)
  const [job, setJob] = useState<{ id: string; cursor: string | null; version?: number }>()
  const [order, setOrder] = useState<OrderDetail>()
  const [confirmation, setConfirmation] = useState<Receipt>()
  const [creating, setCreating] = useState(false)
  const [receiving, setReceiving] = useState(false)
  const [review, setReview] = useState<OpenReview>()
  const [date, setDate] = useState(todayInDhaka)
  const [pending, setPending] = useState(false)
  const [reading, setReading] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [readError, setReadError] = useState('')
  const inFlight = useRef(false)
  const details = useRef<HTMLElement>(null)
  const orderId = job?.id

  useEffect(() => {
    if (creating || receiving || orderId) details.current?.focus()
  }, [creating, receiving, orderId])

  useEffect(() => {
    if (!job) return
    const controller = new AbortController()
    void readPurchaseOrder(token, job.id, job.cursor, controller.signal).then(next => {
      if (controller.signal.aborted) return
      if (job.cursor && job.version !== next.version) {
        setOrder(undefined)
        setJob({ id: job.id, cursor: null })
        return
      }
      setOrder(previous => job.cursor && previous
        ? { ...next, pending_reviews: [...previous.pending_reviews, ...next.pending_reviews] }
        : next)
      setReading(false)
    }).catch(failure => {
      if (controller.signal.aborted) return
      if (failure instanceof ApiError && failure.status === 401) onExpired()
      else {
        setReadError(message(failure))
        setReading(false)
      }
    })
    return () => controller.abort()
  }, [token, job, onExpired])

  function loadOrder(id: string, cursor: string | null = null) {
    setReadError('')
    setReading(true)
    if (!cursor) setOrder(undefined)
    setJob({ id, cursor, version: cursor ? order?.version : undefined })
  }

  async function save(next: NonNullable<typeof draft>) {
    if (inFlight.current || (draft && draft.key !== next.key)) return
    inFlight.current = true
    setPending(true)
    onBusy(true)
    setDraft(next)
    setError('')
    setNotice('')
    try {
      const result = await submitPurchase(token, storageKey, next)
      if (result.kind === 'order') {
        setConfirmation(undefined)
        loadOrder(result.order.id)
        setNotice('ক্রয় আদেশ তৈরি হয়েছে।')
      } else {
        loadOrder(result.receipt.order.id)
        setConfirmation(result.receipt)
        setNotice(result.receipt.pending_lines.length ? 'অসম্পূর্ণ লাইন যাচাইয়ের জন্য রাখা হয়েছে।'
          : 'পণ্য গ্রহণ সংরক্ষণ হয়েছে।')
      }
      setListRevision(value => value + 1)
      setDraft(undefined)
      setCreating(false)
      setReceiving(false)
      setReview(undefined)
    } catch (failure) {
      setDraft(getPurchaseDraft(storageKey))
      if (failure instanceof ApiError && failure.status === 401) onExpired()
      else {
        if (failure instanceof ApiError && failure.code === 'BUSINESS_DATE_CHANGED') setDate(todayInDhaka())
        if (failure instanceof ApiError && failure.code === 'VERSION_CONFLICT' && next.kind === 'receive') {
          setReceiving(false)
          setReview(undefined)
          loadOrder(next.orderId)
          setListRevision(value => value + 1)
        }
        setError(message(failure))
      }
    } finally {
      setPending(false)
      onBusy(false)
      inFlight.current = false
    }
  }

  function receive(item?: OpenReview) {
    setDate(todayInDhaka())
    setReceiving(true)
    setReview(item)
    setError('')
    setNotice('')
  }

  function open(id: string) {
    loadOrder(id)
    setCreating(false)
    setReceiving(false)
    setReview(undefined)
    setError('')
    setNotice('')
  }

  return (
    <div className="purchases">
      {notice && <p className="notice" role="status">{notice}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {draft && <div className="notice purchase-retry" role="status">
        <span>{pending ? 'অনুরোধ পাঠানো হচ্ছে…' : 'আগের অনুরোধের ফল জানা যায়নি। একই অনুরোধ আবার পাঠান।'}</span>
        <button type="button" className="secondary" disabled={pending} onClick={() => void save(draft)}>আগের অনুরোধ আবার পাঠান</button>
      </div>}
      <div className="purchase-grid" data-form-open={creating || receiving}>
        <section className="ledger-panel purchase-list" aria-labelledby="orders-title">
          <div className="purchase-heading">
            <h2 id="orders-title">ক্রয় আদেশ</h2>
            <button type="button" className="primary" disabled={Boolean(draft) || pending || creating} onClick={() => {
              setCreating(true)
              setReceiving(false)
              setError('')
              setNotice('')
            }}>নতুন ক্রয় আদেশ</button>
          </div>
          <OrderList key={listRevision} access={{ token, onExpired }} busy={pending} selected={orderId} onOpen={open} />
        </section>
        {creating ? (
          <section ref={details} tabIndex={-1} className="ledger-panel" aria-label="নতুন ক্রয় আদেশ">
            <h2>নতুন ক্রয় আদেশ</h2>
            <OrderForm access={{ token, onExpired }} busy={pending || Boolean(draft)}
              onSave={(supplier: Supplier, expected, items: OrderItem[]) => void save(orderDraft(supplier.id, expected, items))} />
            <button type="button" className="secondary purchase-cancel" disabled={pending}
              onClick={() => setCreating(false)}>ফিরে যান</button>
          </section>
        ) : orderId && (
          <section ref={details} tabIndex={-1} className="ledger-panel" aria-label="ক্রয় আদেশের বিস্তারিত" aria-busy={reading}>
            {reading && <p role="status">আদেশের বিস্তারিত লোড হচ্ছে…</p>}
            {readError && <><p className="error" role="alert">{readError}</p>
              <button className="secondary" type="button" onClick={() => loadOrder(orderId)}>আবার লোড করুন</button></>}
            {order && (receiving ? <>
              <h2>{review ? 'যাচাইয়ের তথ্য ঠিক করুন' : 'পণ্য গ্রহণ'}</h2>
              <ReceiveForm key={review?.review_id ?? order.id} order={order} review={review} date={date}
                busy={pending || Boolean(draft) || reading} name={id => order.product_names[id] ?? id} onCancel={() => setReceiving(false)}
                onSave={(invoice, reconciled, items: ReceiveItem[]) => void save(receiptDraft(order, date, invoice, reconciled, items))} />
            </> : <RecordView order={order} confirmation={confirmation} busy={pending || Boolean(draft) || reading}
              onReceive={() => receive()} onReview={receive} onRefresh={() => loadOrder(order.id)}
              onMore={() => loadOrder(order.id, order.next_review_cursor)} />)}
          </section>
        )}
      </div>
    </div>
  )
}
