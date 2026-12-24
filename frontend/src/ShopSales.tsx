import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError } from './auth'
import { jsonWithInteger, priceToPaisa, readProduct, unitQuantity } from './catalog'
import type { Product } from './catalog'
import { formatPaisa, todayInDhaka } from './customers'
import type { Customer } from './customers'
import { Picker } from './PurchaseForms'
import { invoiceIdPattern, paymentMethods, readInvoice, readSalesDraft, submitSaleOperation } from './sales'
import type { Invoice, SalesDraft } from './sales'
import { message } from './useLedgerPages'
import './sales.css'

type Access = { token: string; onExpired: () => void }
type Save = (path: string, body: string) => void

function value(data: FormData, name: string) {
  return String(data.get(name) ?? '').trim()
}

function amount(data: FormData, name: string) {
  const text = value(data, name)
  return text ? priceToPaisa(text) : 0n
}

function invalid(text: string): never {
  throw new Error(text)
}

function Checkout({ access, busy, onSave, remember }: {
  access: Access; busy: boolean; onSave: Save; remember: (product: Product) => void
}) {
  const [items, setItems] = useState<{ id: string; product: Product }[]>([])
  const [customer, setCustomer] = useState<Customer>()
  const [picker, setPicker] = useState<'products' | 'customers'>('products')
  const [error, setError] = useState('')
  const date = todayInDhaka()

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    setError('')
    try {
      if (!items.length) invalid('অন্তত একটি পণ্য যোগ করুন।')
      const lines = items.map(({ id, product }) => {
        const quantity = unitQuantity(value(fields, 'qty-' + id), 3)
        if (!quantity || product.selling_price_paisa === null) invalid('পণ্যের মূল্য ও পরিমাণ যাচাই করুন।')
        return { product_id: product.id, expected_product_version: product.version, unit: value(fields, 'unit-' + id), quantity }
      })
      const tenders = Object.keys(paymentMethods).flatMap(method => {
        const tender = amount(fields, method)
        if (tender === undefined || tender > 100_000_000n) invalid('প্রাপ্ত পেমেন্টের অঙ্ক যাচাই করুন।')
        return tender ? [{ method, amount_paisa: Number(tender) }] : []
      })
      const discount = amount(fields, 'discount')
      if (discount === undefined || discount > 100_000_000n) invalid('ছাড়ের অঙ্ক যাচাই করুন।')
      onSave('/sales', JSON.stringify({ items: lines, customer_id: customer?.id ?? null,
        payment_split: tenders, discount_paisa: Number(discount), expected_business_date: date }))
    } catch (failure) { setError(message(failure)) }
  }

  return <section className="ledger-panel sales-section">
    <h2>নতুন পণ্যভিত্তিক বিক্রি</h2>
    <div className="posting-actions">
      <button type="button" className="secondary" disabled={busy} aria-pressed={picker === 'products'} onClick={() => setPicker('products')}>পণ্য বাছুন</button>
      <button type="button" className="secondary" disabled={busy} aria-pressed={picker === 'customers'} onClick={() => setPicker('customers')}>গ্রাহক বাছুন</button>
    </div>
    {picker === 'products'
      ? <Picker<Product> key="products" access={access} kind="products" disabled={busy || items.length >= 25} onPick={product => {
        remember(product)
        setItems(current => [...current, { id: crypto.randomUUID(), product }])
      }} />
      : <Picker<Customer> key="customers" access={access} kind="customers" disabled={busy} onPick={setCustomer} />}
    <p>গ্রাহক <strong>{customer?.name ?? 'বাছাই করা হয়নি'}</strong>{customer && <> <button className="secondary"
      type="button" disabled={busy} onClick={() => setCustomer(undefined)}>গ্রাহক সরান</button></>}</p>
    {error && <p className="error" role="alert">{error}</p>}
    <form onSubmit={submit}>
      <fieldset className="customer-fields" disabled={busy}>
        {items.map(({ id, product }) => <div className="purchase-fields" key={id}>
          <strong className="purchase-wide">{product.name} · {product.selling_price_paisa === null ? 'মূল্য নেই' : formatPaisa(product.selling_price_paisa)} / {product.base_unit}</strong>
          <label>একক <select name={'unit-' + id}><option>{product.base_unit}</option>
            {product.units.map(unit => <option key={unit.name}>{unit.name}</option>)}</select></label>
          <label>পরিমাণ <input name={'qty-' + id} inputMode="decimal" required /></label>
          <button type="button" className="secondary" onClick={() => setItems(current => current.filter(item => item.id !== id))}>লাইন সরান</button>
        </div>)}
        <div className="sales-fields">
          <label>ছাড় (টাকা) <input name="discount" inputMode="decimal" /></label>
          {Object.entries(paymentMethods).map(([id, label]) => <label key={id}>প্রাপ্ত {label} (টাকা)
            <input name={id} inputMode="decimal" /></label>)}
        </div>
        <p className="hint">হিসাবের তারিখ {date} (ঢাকা)। কোনো টাকা বাকি থাকলে গ্রাহক বাছুন।</p>
        <div><button className="primary">{busy ? 'সংরক্ষণ হচ্ছে…' : 'বিক্রি সংরক্ষণ করুন'}</button></div>
      </fieldset>
    </form>
  </section>
}

function InvoiceChange({ invoice, change, busy, save, close, names }: {
  invoice: Invoice; change: 'returns' | 'adjustments'; busy: boolean; save: Save; close: () => void; names: Record<string, string>
}) {
  const [error, setError] = useState('')
  const returning = change === 'returns'
  const date = todayInDhaka()
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    setError('')
    try {
      const reason = value(data, 'reason')
      if (Array.from(reason).length < 3 || Array.from(reason).length > 200) invalid('কারণ ৩ থেকে ২০০ অক্ষরের মধ্যে লিখুন।')
      const movement = (name: string) => {
        const cost = amount(data, name)
        if (cost === undefined) invalid('পেমেন্ট বা ফেরতের অঙ্ক ঠিক করুন।')
        if (cost === 0n) return 'null'
        if (!data.has(name + '-confirmed')) invalid('টাকা দেওয়া বা নেওয়া হয়েছে কি না নিশ্চিত করুন।')
        return jsonWithInteger({ method: value(data, name + '-method'), confirmed: true }, 'amount_paisa', cost)
      }
      const header = JSON.stringify({ expected_version: invoice.version, expected_business_date: date, reason })
      const base = header.slice(0, -1) + ',"refund":' + movement('refund')
      let body: string
      if (returning) {
        const lines = invoice.items.flatMap(line => {
          const raw = value(data, line.id)
          if (!raw) return []
          const quantity = unitQuantity(raw, 3)
          if (!quantity) invalid('ফেরতের পরিমাণ ঠিক করুন।')
          return [{ original_line_id: line.id, quantity, condition: value(data, 'condition-' + line.id) }]
        })
        if (!lines.length) invalid('অন্তত একটি পণ্যের ফেরতের পরিমাণ দিন।')
        body = base + ',"lines":' + JSON.stringify(lines) + '}'
      } else {
        const prices = invoice.items.flatMap(line => {
          if (!value(data, line.id)) return []
          const price = amount(data, line.id)
          if (price === undefined) invalid('নতুন মূল্য ঠিক করুন।')
          return [jsonWithInteger({ original_line_id: line.id }, 'base_unit_price_paisa', price)]
        })
        const discount = value(data, 'discount') ? amount(data, 'discount') : null
        if (discount === undefined || (discount !== null && discount > 100_000_000n)) invalid('ছাড়ের অঙ্ক ঠিক করুন।')
        if (!prices.length && discount === null) invalid('নতুন মূল্য বা ছাড় লিখুন।')
        body = base + ',"payment":' + movement('payment') + ',"changes":{"prices":[' + prices.join(',') +
          '],"discount_paisa":' + String(discount) + '}}'
      }
      save('/sales/' + invoice.id + '/' + change, body)
    } catch (failure) { setError(message(failure)) }
  }

  return <form onSubmit={submit} className="sales-change">
    <h3>{returning ? 'পণ্য ফেরত' : 'চালানের মূল্য সংশোধন'}</h3>
    {error && <p className="error" role="alert">{error}</p>}
    <fieldset className="customer-fields" disabled={busy}>
      {invoice.items.filter(line => !returning || line.remaining_returnable_quantity !== '0').map((line, index) =>
        <div className="purchase-fields" key={line.id}>
          <strong className="purchase-wide">{names[line.product_id] ?? 'পণ্য ' + (index + 1)} · {line.unit}
            {returning ? ' · ফেরতযোগ্য ' + line.remaining_returnable_quantity + ' ' + line.unit : ''}</strong>
          <label>{returning ? 'ফেরতের পরিমাণ (' + line.unit + ')' : 'মূল এককের নতুন মূল্য (টাকা)'}
            <input name={line.id} inputMode="decimal" /></label>
          {returning && <label>অবস্থা <select name={'condition-' + line.id}>
            <option value="sellable">বিক্রয়যোগ্য</option><option value="damaged">ক্ষতিগ্রস্ত</option>
          </select></label>}
        </div>)}
      {!returning && <label>নতুন মোট ছাড় (টাকা) <input name="discount" inputMode="decimal" /></label>}
      {(returning ? ['refund'] : ['refund', 'payment']).map(field => <div className="sales-fields" key={field}>
        <label>{field === 'refund' ? 'ফেরত দেওয়া টাকা' : 'অতিরিক্ত প্রাপ্ত টাকা'} <input name={field} inputMode="decimal" /></label>
        <label>মাধ্যম <select name={field + '-method'}>{Object.entries(paymentMethods).map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select></label>
        <label className="catalog-check"><input type="checkbox" name={field + '-confirmed'} /> টাকা লেনদেন নিশ্চিত করছি</label>
      </div>)}
      <label>কারণ <input name="reason" required /></label>
      <p className="hint">হিসাবের তারিখ {date} (ঢাকা)।</p>
      <div className="posting-actions">
        <button className="primary">{returning ? 'ফেরত সংরক্ষণ করুন' : 'সংশোধন সংরক্ষণ করুন'}</button>
        <button type="button" className="secondary" onClick={close}>ফিরে যান</button>
      </div>
    </fieldset>
  </form>
}

export default function ShopSales({ token, scope, onExpired, onBusy }: Access & { scope: string; onBusy: (busy: boolean) => void }) {
  const storage = 'hishabai:sale:' + scope
  const [draft, setDraft] = useState(() => readSalesDraft(storage))
  const [view, setView] = useState<'checkout' | 'invoice' | 'schedule'>('checkout')
  const [invoice, setInvoice] = useState<Invoice>()
  const [lookup, setLookup] = useState<{ id: string }>()
  const [change, setChange] = useState<'returns' | 'adjustments'>()
  const [names, setNames] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const writing = useRef(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    if (!lookup) return
    const controller = new AbortController()
    void readInvoice(token, lookup.id, controller.signal).then(value => {
      if (controller.signal.aborted) return
      setInvoice(value)
      const ids = [...new Set(value.items.map(line => line.product_id))]
      void Promise.allSettled(ids.map(id => readProduct(token, id, controller.signal))).then(products => {
        if (!controller.signal.aborted) setNames(current => ({
          ...current,
          ...Object.fromEntries(products.flatMap(result => result.status === 'fulfilled' ? [[result.value.id, result.value.name]] : [])),
        }))
      })
    }).catch(failure => {
      if (controller.signal.aborted) return
      if (failure instanceof ApiError && failure.status === 401) onExpired()
      else setError(message(failure))
    })
    return () => controller.abort()
  }, [lookup, onExpired, token])

  async function send(next: SalesDraft) {
    if (writing.current) return
    writing.current = true
    setBusy(true)
    onBusy(true)
    setError('')
    setNotice('')
    try {
      const result = await submitSaleOperation(token, storage, next)
      setDraft(undefined)
      if (result.invoice) {
        setInvoice(result.invoice)
        setLookup({ id: result.invoice.id })
        setView('invoice')
        setChange(undefined)
        setNotice('চালান সংরক্ষণ হয়েছে।')
      } else setNotice('পণ্যভিত্তিক বিক্রি শুরুর তারিখ ' + result.effectiveDate + ' নির্ধারিত হয়েছে।')
    } catch (failure) {
      setDraft(readSalesDraft(storage))
      if (failure instanceof ApiError && failure.status === 401) onExpired()
      else {
        setError(message(failure))
        if (failure instanceof ApiError && failure.code === 'VERSION_CONFLICT' && invoice) {
          setChange(undefined)
          setInvoice(undefined)
          setLookup({ id: invoice.id })
        }
      }
    } finally {
      writing.current = false
      setBusy(false)
      onBusy(false)
    }
  }

  const save: Save = (path, body) => { if (!draft) void send({ path, body, key: crypto.randomUUID() }) }
  const disabled = busy || Boolean(draft)
  return <>
    <div className="report-tabs" role="group" aria-label="বিক্রির কাজ">
      {([['checkout', 'নতুন বিক্রি'], ['invoice', 'চালান খুঁজুন'], ['schedule', 'চালুর তারিখ']] as const).map(([id, text]) =>
        <button type="button" className="secondary" key={id} aria-pressed={view === id} disabled={busy} onClick={() => {
          setView(id); setError(''); setNotice(''); setChange(undefined)
        }}>{text}</button>)}
    </div>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="notice" role="status">{notice}</p>}
    {draft && <div className="notice"><p>আগের অনুরোধের ফল জানতে একই অনুরোধ আবার পাঠান।</p>
      <button type="button" className="secondary" disabled={busy} onClick={() => void send(draft)}>আগের অনুরোধ আবার পাঠান</button></div>}
    {view === 'checkout' && <Checkout access={{ token, onExpired }} busy={disabled} onSave={save}
      remember={product => setNames(current => ({ ...current, [product.id]: product.name }))} />}
    {view === 'schedule' && <section className="ledger-panel">
      <h2>পণ্যভিত্তিক বিক্রি চালু করুন</h2>
      <p>ঢাকার আগামী কোনো তারিখ বাছুন। ওই তারিখ থেকে বিক্রি পণ্য ধরে রেকর্ড করতে হবে।</p>
      <form onSubmit={event => {
        event.preventDefault()
        const fields = new FormData(event.currentTarget)
        const date = value(fields, 'date')
        if (date <= todayInDhaka()) { setError('ঢাকার আজকের পরের একটি তারিখ বাছুন।'); return }
        save('/shop/sales-mode/activate', JSON.stringify({ effective_business_date: date, expected_version: 1, confirmed: fields.has('confirm') }))
      }}><fieldset disabled={disabled} className="customer-fields">
        <label>চালুর তারিখ <input type="date" name="date" required /></label>
        <label className="catalog-check"><input type="checkbox" name="confirm" required /> তারিখ ও নিয়ম নিশ্চিত করছি</label>
        <div><button className="primary">চালুর তারিখ সংরক্ষণ করুন</button></div>
      </fieldset></form>
    </section>}
    {view === 'invoice' && <section className="ledger-panel">
      <h2>বিক্রির চালান</h2>
      <form className="customer-search" onSubmit={event => {
        event.preventDefault()
        const id = value(new FormData(event.currentTarget), 'invoice')
        setError(''); setNotice('')
        if (!invoiceIdPattern.test(id)) { setError('চালানের পুরো নম্বর দিন।'); return }
        setInvoice(undefined); setChange(undefined); setLookup({ id })
      }}><input name="invoice" aria-label="চালান নম্বর" placeholder="চালান নম্বর" required />
        <button className="secondary" disabled={busy}>খুঁজুন</button></form>
      {invoice && <>
        <p className="sales-id">চালান নম্বর <span dir="ltr">{invoice.id}</span> <button className="secondary" type="button"
          onClick={() => void navigator.clipboard.writeText(invoice.id).then(() => setNotice('চালান নম্বর কপি হয়েছে।'))
            .catch(() => setError('স্বয়ংক্রিয়ভাবে কপি করা যায়নি। চালান নম্বর নির্বাচন করে কপি করুন।'))}>
          নম্বর কপি করুন
        </button></p>
        <dl className="catalog-data">
          <div><dt>মূল মোট</dt><dd>{formatPaisa(invoice.total_paisa)}</dd></div>
          <div><dt>সংশোধিত মোট</dt><dd>{formatPaisa(invoice.effective_total_paisa)}</dd></div>
          <div><dt>মূল প্রাপ্ত টাকা</dt><dd>{formatPaisa(invoice.paid_paisa)}</dd></div>
          <div><dt>বর্তমান বাকি</dt><dd>{formatPaisa(invoice.remaining_due_paisa)}</dd></div>
        </dl>
        <ul className="ledger-entries">{invoice.items.map((line, index) => <li key={line.id}>
          <span>{names[line.product_id] ?? 'পণ্য ' + (index + 1)} · {line.quantity} {line.unit}</span>
          <strong>{formatPaisa(line.effective_net_paisa)}</strong></li>)}</ul>
        {invoice.payment_split.length > 0 && <p>পেমেন্ট {invoice.payment_split.map(item =>
          paymentMethods[item.method] + ' ' + formatPaisa(item.amount_paisa)).join(' · ')}</p>}
        <div className="posting-actions">
          <button className="secondary" type="button" disabled={disabled || invoice.items.every(line => line.remaining_returnable_quantity === '0')}
            onClick={() => setChange('returns')}>পণ্য ফেরত</button>
          <button className="secondary" type="button" disabled={disabled || invoice.changes.some(item => item.kind === 'return')}
            onClick={() => setChange('adjustments')}>মূল্য সংশোধন</button>
        </div>
        {change && <InvoiceChange key={change + invoice.version} invoice={invoice} change={change}
          busy={disabled} save={save} close={() => setChange(undefined)} names={names} />}
        {invoice.changes.length > 0 && <><h3>পরিবর্তনের ইতিহাস</h3><ul>{invoice.changes.map(item => <li key={item.id}>
          {item.business_date} · {item.kind === 'return' ? 'ফেরত' : 'সংশোধন'} · {item.reason} · {formatPaisa(item.revenue_delta_paisa)}
        </li>)}</ul></>}
      </>}
    </section>}
  </>
}
