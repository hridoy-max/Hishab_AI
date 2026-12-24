import { useState } from 'react'
import type { FormEvent } from 'react'
import { priceInput, priceToPaisa, unitQuantity } from './catalog'
import type { Product, Supplier } from './catalog'
import type { Page } from './customers'
import type { OpenReview, Order, OrderItem, ReceiveItem } from './purchases'
import { useLedgerPages } from './useLedgerPages'

type Access = { token: string; onExpired: () => void }

function PickerResults<T extends { id: string; name: string }>({ access, path, onPick, disabled }: {
  access: Access; path: string; onPick: (item: T) => void; disabled: boolean
}) {
  const { page, pending, error, load } = useLedgerPages<Page<T>>(access, path)
  return (
    <div aria-busy={pending}>
      {pending && <p role="status">তালিকা লোড হচ্ছে…</p>}
      {error && <><p className="error" role="alert">{error}</p><button type="button" className="secondary" onClick={() => load(null)}>আবার লোড করুন</button></>}
      {page?.items.length === 0 && <p className="hint">কোনো রেকর্ড পাওয়া যায়নি।</p>}
      <ul className="purchase-options">
        {page?.items.map(item => <li key={item.id}><button type="button" className="secondary"
          disabled={disabled} onClick={() => onPick(item)}>{item.name}</button></li>)}
      </ul>
      {!error && page?.next_cursor && <button type="button" className="secondary" disabled={pending}
        onClick={() => load(page.next_cursor)}>আরও দেখুন</button>}
    </div>
  )
}

export function Picker<T extends { id: string; name: string }>({ access, kind, onPick, disabled, archived = false }: {
  access: Access; kind: 'suppliers' | 'products' | 'customers'; onPick: (item: T) => void; disabled: boolean; archived?: boolean
}) {
  const [query, setQuery] = useState('')
  const label = { suppliers: 'সরবরাহকারী', products: 'পণ্য', customers: 'গ্রাহক' }[kind]
  return (
    <section className="purchase-picker" aria-label={label + ' বাছাই'}>
      <form role="search" className="customer-search" onSubmit={event => {
        event.preventDefault()
        setQuery(String(new FormData(event.currentTarget).get('query') ?? '').trim())
      }}>
        <input name="query" type="search" aria-label={label + ' খুঁজুন'}
          placeholder={kind === 'suppliers' ? 'সরবরাহকারীর নাম' : 'পণ্যের নাম, SKU বা বারকোড'} maxLength={100} />
        <button className="secondary" disabled={disabled}>খুঁজুন</button>
      </form>
      <PickerResults<T> key={query + ':' + archived} access={access}
        path={'/' + kind + '?limit=8&q=' + encodeURIComponent(query) + (archived ? '&archived=true' : '')}
        disabled={disabled} onPick={onPick} />
    </section>
  )
}

function field(data: FormData, name: string) {
  return String(data.get(name) ?? '').trim()
}

export function OrderForm({ access, busy, onSave }: {
  access: Access
  busy: boolean
  onSave: (supplier: Supplier, date: string, items: OrderItem[]) => void
}) {
  const [supplier, setSupplier] = useState<Supplier>()
  const [picker, setPicker] = useState<'suppliers' | 'products'>('suppliers')
  const [lines, setLines] = useState<{ id: string; product: Product }[]>([])
  const [error, setError] = useState('')

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    if (!supplier || !lines.length) {
      setError('একজন সরবরাহকারী ও অন্তত একটি পণ্য বাছুন।')
      return
    }
    const data = new FormData(event.currentTarget)
    const items: OrderItem[] = []
    for (const { id, product } of lines) {
      const quantity = unitQuantity(field(data, 'qty-' + id), 3)
      const cost = field(data, 'cost-' + id)
      const estimate = cost ? priceToPaisa(cost) : null
      if (!quantity || estimate === undefined) {
        setError(product.name + ' পণ্যের পরিমাণ বা আনুমানিক খরচ ঠিক করুন।')
        return
      }
      items.push({
        product_id: product.id, unit_version: product.unit_version,
        unit: field(data, 'unit-' + id), quantity, estimated_cost_paisa: estimate,
      })
    }
    setError('')
    onSave(supplier, field(data, 'expected'), items)
  }

  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="purchase-pickers">
        <div className="posting-actions">
          <button type="button" className="secondary" aria-pressed={picker === 'suppliers'} disabled={busy}
            onClick={() => setPicker('suppliers')}>সরবরাহকারী বাছুন</button>
          <button type="button" className="secondary" aria-pressed={picker === 'products'} disabled={busy || lines.length >= 25}
            onClick={() => setPicker('products')}>পণ্য বাছুন</button>
        </div>
        {picker === 'suppliers' ? <Picker<Supplier> key="suppliers" access={access} kind="suppliers" disabled={busy} onPick={item => {
          setSupplier(item)
          setPicker('products')
        }} /> : <Picker<Product> key="products" access={access} kind="products" disabled={busy || lines.length >= 25} onPick={item => {
          setLines(current => [...current, { id: crypto.randomUUID(), product: item }])
        }} />}
      </div>
      <form onSubmit={submit}>
        <fieldset className="customer-fields" disabled={busy}>
          <p className="purchase-summary">সরবরাহকারী <strong>{supplier?.name ?? 'বাছাই করা হয়নি'}</strong></p>
          <div><label htmlFor="purchase-expected">সম্ভাব্য পৌঁছানোর তারিখ (ঐচ্ছিক)</label>
            <input id="purchase-expected" type="date" name="expected" /></div>
          {lines.map(({ id, product }) => (
            <div className="purchase-fields" key={id}>
              <h3 className="purchase-wide">{product.name}</h3>
              <div><label htmlFor={'unit-' + id}>একক</label>
                <select id={'unit-' + id} name={'unit-' + id}>
                  <option value={product.base_unit}>{product.base_unit}</option>
                  {product.units.map(unit => <option key={unit.name} value={unit.name}>{unit.name} · {unit.base_quantity} {product.base_unit}</option>)}
                </select></div>
              <div><label htmlFor={'qty-' + id}>আদেশের পরিমাণ</label>
                <input id={'qty-' + id} name={'qty-' + id} inputMode="decimal" required /></div>
              <div><label htmlFor={'cost-' + id}>লাইনের মোট আনুমানিক খরচ (ঐচ্ছিক)</label>
                <input id={'cost-' + id} name={'cost-' + id} inputMode="decimal" /></div>
              <button type="button" className="secondary" onClick={() => setLines(items => items.filter(item => item.id !== id))}>লাইন সরান</button>
            </div>
          ))}
          <div><button className="primary">{busy ? 'পাঠানো হচ্ছে…' : 'ক্রয় আদেশ সংরক্ষণ করুন'}</button></div>
        </fieldset>
      </form>
    </>
  )
}

export function ReceiveForm({ order, review, date, busy, name, onSave, onCancel }: {
  order: Order
  review?: OpenReview
  date: string
  busy: boolean
  name: (id: string) => string
  onSave: (invoice: string, reconciled: boolean, items: ReceiveItem[]) => void
  onCancel: () => void
}) {
  const [rows, setRows] = useState(() => [crypto.randomUUID()])
  const [error, setError] = useState('')

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const data = new FormData(event.currentTarget)
    const invoice = field(data, 'invoice')
    if (Array.from(invoice).length > 100) {
      setError('চালান নম্বর ১০০ অক্ষরের মধ্যে লিখুন।')
      return
    }
    const items: ReceiveItem[] = []
    for (const key of rows) {
      const rawQuantity = field(data, 'qty-' + key)
      const rawCost = field(data, 'cost-' + key)
      const quantity = rawQuantity ? unitQuantity(rawQuantity, 3) : null
      const cost = rawCost ? priceToPaisa(rawCost) : null
      const invoiceLine = field(data, 'invoice-line-' + key)
      const description = field(data, 'description-' + key)
      if (quantity === undefined || cost === undefined || Array.from(invoiceLine).length > 100 || Array.from(description).length > 200) {
        setError('চালান লাইনের পরিমাণ, খরচ, নম্বর বা বিবরণ ঠিক করুন।')
        return
      }
      items.push({
        order_line_id: field(data, 'order-line-' + key) || null,
        quantity, cost_paisa: cost, invoice_line: invoiceLine || null, description: description || null,
        confirmed: data.get('confirmed-' + key) === 'on',
        invoice_line_complete: data.get('complete-' + key) === 'on',
        review_id: review?.review_id ?? null,
      })
    }
    setError('')
    onSave(invoice, data.get('charges') === 'on', items)
  }

  return (
    <form onSubmit={submit}>
      {error && <p className="error" role="alert">{error}</p>}
      <fieldset disabled={busy} className="customer-fields">
        <p className="hint">হিসাবের তারিখ <time dateTime={date}>{date}</time> (ঢাকা)</p>
        <div><label htmlFor="invoice-ref">সরবরাহকারীর চালান নম্বর</label>
          <input id="invoice-ref" name="invoice" defaultValue={review?.invoice_ref ?? ''} /></div>
        <label className="catalog-check"><input type="checkbox" name="charges" /> চালানের সব চার্জ মিলিয়ে দেখেছি</label>
        {rows.map((key, index) => (
          <div key={key} className="purchase-fields purchase-receive-line">
            <h3 className="purchase-wide">চালান লাইন {new Intl.NumberFormat('bn-BD').format(index + 1)}</h3>
            <div className="purchase-wide"><label htmlFor={'order-line-' + key}>আদেশের লাইন</label>
              <select id={'order-line-' + key} name={'order-line-' + key} defaultValue={review?.candidate.order_line_id ?? ''}>
                <option value="">লাইনের সঙ্গে মেলেনি</option>
                {order.items.map((line, position) => (
                  <option key={line.id} value={line.id}>{position + 1}. {name(line.product_id)} · {line.unit}</option>
                ))}
              </select></div>
            <div><label htmlFor={'invoice-line-' + key}>চালানের লাইন নম্বর</label>
              <input id={'invoice-line-' + key} name={'invoice-line-' + key} defaultValue={review?.candidate.invoice_line ?? ''} /></div>
            <div><label htmlFor={'qty-' + key}>প্রাপ্ত পরিমাণ (আদেশের এককে)</label>
              <input id={'qty-' + key} name={'qty-' + key} inputMode="decimal" defaultValue={review?.candidate.quantity ?? ''} /></div>
            <div><label htmlFor={'cost-' + key}>লাইনের মোট নিট খরচ (টাকা)</label>
              <input id={'cost-' + key} name={'cost-' + key} inputMode="decimal" defaultValue={priceInput(review?.candidate.cost_paisa ?? null)} /></div>
            <div><label htmlFor={'description-' + key}>বিবরণ (ঐচ্ছিক)</label>
              <input id={'description-' + key} name={'description-' + key} defaultValue={review?.candidate.description ?? ''} /></div>
            <label className="catalog-check"><input type="checkbox" name={'confirmed-' + key} /> পাওয়া পণ্য ও পরিমাণ নিশ্চিত</label>
            <label className="catalog-check"><input type="checkbox" name={'complete-' + key} /> চালানের লাইনের তথ্য সম্পূর্ণ</label>
            {!review && rows.length > 1 && <button className="secondary" type="button"
              onClick={() => setRows(current => current.filter(row => row !== key))}>লাইন সরান</button>}
          </div>
        ))}
        {!review && <div><button className="secondary" type="button" disabled={rows.length === 25}
          onClick={() => setRows(current => [...current, crypto.randomUUID()])}>চালান লাইন যোগ করুন</button></div>}
        <p className="hint">খরচ জানা না থাকলে ঘর খালি রাখুন। নিশ্চিতভাবে বিনামূল্যে পেলে ০ লিখুন। অসম্পূর্ণ লাইন যাচাইয়ের জন্য জমা হবে।</p>
        <div className="posting-actions">
          <button className="primary">{busy ? 'পাঠানো হচ্ছে…' : 'প্রাপ্তি সংরক্ষণ করুন'}</button>
          <button type="button" className="secondary" onClick={onCancel}>ফিরে যান</button>
        </div>
      </fieldset>
    </form>
  )
}
