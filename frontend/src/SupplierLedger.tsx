import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError } from './auth'
import { priceToPaisa } from './catalog'
import { formatPaisa, todayInDhaka } from './customers'
import { paymentDraft, readPaymentDraft, submitSupplierPayment } from './supplierPayments'
import type { PaymentDraft, PaymentMethod, SupplierLedgerPage, SupplierTransaction } from './supplierPayments'
import SupplierReturn from './SupplierReturn'
import { message, useLedgerPages } from './useLedgerPages'
import './supplierLedger.css'

const methods: Record<PaymentMethod, string> = { cash: 'নগদ টাকা', bkash: 'বিকাশ', nagad: 'নগদ (Nagad)', bank: 'ব্যাংক' }
const kinds = { receipt: 'পণ্য গ্রহণ', payment: 'পেমেন্ট', return: 'পণ্য ফেরত' }
const clock = new Intl.DateTimeFormat('bn-BD', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Dhaka', hourCycle: 'h23',
})

export default function SupplierLedger({ token, scope, supplierId, onExpired, onBusy }: {
  token: string; scope: string; supplierId: string; onExpired: () => void; onBusy: (busy: boolean) => void
}) {
  const storage = 'hishabai:supplier-payment:' + scope + ':' + supplierId
  const [draft, setDraft] = useState(() => readPaymentDraft(storage))
  const [editing, setEditing] = useState(false)
  const [saving, setSaving] = useState(false)
  const [date, setDate] = useState(todayInDhaka)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [returning, setReturning] = useState<SupplierTransaction>()
  const [returnBusy, setReturnBusy] = useState(false)
  const busy = useRef(false)
  const { page, pending, error: ledgerError, load } = useLedgerPages<SupplierLedgerPage>(
    { token, onExpired }, '/suppliers/' + encodeURIComponent(supplierId) + '/ledger',
  )
  const receipts = page?.items.filter(item => item.kind === 'receipt' && (item.remaining_paisa ?? 0n) > 0n) ?? []

  async function save(next: PaymentDraft) {
    if (busy.current) return
    busy.current = true
    setSaving(true)
    onBusy(true)
    setError('')
    setNotice('')
    try {
      await submitSupplierPayment(token, storage, next)
      setDraft(undefined)
      setEditing(false)
      setNotice('পেমেন্ট সংরক্ষণ হয়েছে।')
      load(null)
    } catch (failure) {
      setDraft(readPaymentDraft(storage))
      if (failure instanceof ApiError && failure.status === 401) onExpired()
      else {
        setError(message(failure))
        if (failure instanceof ApiError && failure.code === 'BUSINESS_DATE_CHANGED') setDate(todayInDhaka())
        if (failure instanceof ApiError && failure.code === 'AMOUNT_EXCEEDS_PAYABLE') {
          setEditing(false)
          load(null)
        }
      }
    } finally {
      busy.current = false
      setSaving(false)
      onBusy(false)
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (draft || saving || pending) return
    const data = new FormData(event.currentTarget)
    const total = priceToPaisa(String(data.get('total') ?? ''))
    const method = String(data.get('method')) as PaymentMethod
    if (!total || !Object.hasOwn(methods, method)) {
      setError('পরিশোধের সঠিক পরিমাণ ও মাধ্যম দিন।')
      return
    }
    const allocations = []
    let sum = 0n
    for (const item of receipts) {
      const input = String(data.get(item.id) ?? '').trim()
      if (!input) continue
      const amount = priceToPaisa(input)
      if (amount === undefined || amount > (item.remaining_paisa ?? 0n)) {
        setError('প্রতিটি চালানে তার বকেয়ার মধ্যে সঠিক অঙ্ক দিন।')
        return
      }
      if (amount === 0n) continue
      allocations.push({ receipt_id: item.id, amount_paisa: amount })
      sum += amount
    }
    if (allocations.length < 1 || allocations.length > 25 || sum !== total) {
      setError('১ থেকে ২৫টি চালানে বরাদ্দ দিন। সব বরাদ্দের যোগফল মোট পরিশোধের সমান হতে হবে।')
      return
    }
    void save(paymentDraft(supplierId, total, method, date, allocations))
  }

  return (
    <section className="supplier-ledger" aria-labelledby="supplier-ledger-title">
      <h3 id="supplier-ledger-title">সরবরাহকারীর খাতা</h3>
      {pending && <p role="status">খাতা লোড হচ্ছে…</p>}
      {ledgerError && <><p className="error" role="alert">{ledgerError}</p>
        <button type="button" className="secondary" disabled={saving} onClick={() => load(null)}>খাতা আবার লোড করুন</button></>}
      {notice && <p className="notice" role="status">{notice}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {draft && <div className="notice">
        <p>আগের পেমেন্টের ফল জানা যায়নি। একই পেমেন্ট আবার পাঠিয়ে যাচাই করুন।</p>
        <button type="button" className="secondary" disabled={saving || pending} onClick={() => void save(draft)}>আগের পেমেন্ট আবার পাঠান</button>
      </div>}
      {returning && <SupplierReturn key={returning.id} access={{ token, onExpired }} scope={scope} receipt={returning}
        onBusy={value => { setReturnBusy(value); onBusy(value) }}
        onClose={() => setReturning(undefined)} onChanged={text => {
          setReturning(undefined)
          setNotice(text)
          load(null)
        }} />}
      {page && !returning && <>
        <div className="ledger-summary"><span>সরবরাহকারীকে মোট দিতে হবে</span>
          <strong className="ledger-money">{formatPaisa(page.payable_paisa)}</strong></div>
        {!draft && !editing && page.payable_paisa > 0n && <button type="button" className="primary"
          disabled={pending || saving} onClick={() => { setDate(todayInDhaka()); setEditing(true); setError(''); setNotice('') }}>পেমেন্ট রেকর্ড করুন</button>}
        {editing && !draft && <form onSubmit={submit} className="supplier-payment">
          <fieldset className="customer-fields" disabled={saving}>
            <p className="hint">ইতিমধ্যে দেওয়া টাকা রেকর্ড করুন। হিসাবের তারিখ <time dateTime={date}>{date}</time> (ঢাকা)।</p>
            <div><label htmlFor="supplier-payment-total">মোট পরিশোধ (টাকা)</label>
              <input id="supplier-payment-total" name="total" inputMode="decimal" required /></div>
            <div><label htmlFor="supplier-payment-method">পরিশোধের মাধ্যম</label>
              <select id="supplier-payment-method" name="method">{Object.entries(methods).map(([id, label]) =>
                <option key={id} value={id}>{label}</option>)}</select></div>
            <h4>চালানে বরাদ্দ (টাকা)</h4>
            {receipts.length === 0 && <p className="hint">বরাদ্দের জন্য আরও লেনদেন থেকে বকেয়া চালান খুঁজুন।</p>}
            {receipts.map(item => <div key={item.id} className="supplier-allocation">
              <label htmlFor={'allocate-' + item.id}>চালান {item.invoice_ref ?? item.id.slice(0, 8)}
                <small>বাকি {formatPaisa(item.remaining_paisa ?? 0n)}</small></label>
              <input id={'allocate-' + item.id} name={item.id} inputMode="decimal" placeholder="০.০০" />
            </div>)}
            {page.next_cursor && !ledgerError && <div><button className="secondary" type="button" disabled={pending}
              onClick={() => load(page.next_cursor)}>আরও চালান খুঁজুন</button></div>}
            <div className="posting-actions">
              <button className="primary" disabled={pending || !receipts.length}>পেমেন্ট সংরক্ষণ করুন</button>
              <button type="button" className="secondary" onClick={() => { setEditing(false); setError('') }}>বন্ধ করুন</button>
            </div>
          </fieldset>
        </form>}
        <h4>লেনদেনের ইতিহাস</h4>
        {page.items.length === 0 && <p className="ledger-empty">কোনো লেনদেন নেই।</p>}
        <ul className="ledger-entries">
          {page.items.map(item => <li key={item.id}>
            <div><strong>{kinds[item.kind]}</strong>
              <small><time dateTime={item.business_date}>{item.business_date}</time>
                {item.invoice_ref && ' · ' + item.invoice_ref}{item.method && ' · ' + methods[item.method]}</small>
            </div>
            <div><strong className="ledger-money">{formatPaisa(item.amount_paisa)}</strong>
              {item.remaining_paisa !== null && <small>বাকি {formatPaisa(item.remaining_paisa)}</small>}
              {item.kind === 'receipt' && !editing && !draft && <button type="button" className="secondary"
                disabled={pending || saving || returnBusy} onClick={() => { setReturning(item); setNotice(''); setError('') }}>পণ্য ফেরত দিন</button>}</div>
          </li>)}
        </ul>
        {page.next_cursor && !ledgerError && <button type="button" className="secondary" disabled={pending || saving}
          onClick={() => load(page.next_cursor)}>আরও লেনদেন দেখুন</button>}
        <p className="hint">হিসাব দেখা হয়েছে <time dateTime={page.as_of}>{clock.format(new Date(page.as_of))}</time> (ঢাকা)</p>
      </>}
    </section>
  )
}
