import { useState } from 'react'
import type { FormEvent } from 'react'
import { normalizeDigits } from './customers'
import { priceInput, priceToPaisa, unitQuantity } from './catalog'
import type { Product, ProductFields, ProductUnit, SupplierFields } from './catalog'

type ProductChanges = ProductFields & { archived: boolean }

interface UnitRow {
  id: string
  name: string
  quantity: string
  confirmed: boolean
}

function field(data: FormData, name: string) {
  return String(data.get(name) ?? '').normalize('NFC').trim()
}

function validLength(text: string, max: number) {
  return Array.from(text).length <= max && !/[\p{Cc}\p{Cs}]/u.test(text)
}

export function ProductForm({ product, busy, onSave, onCancel }: {
  product?: Product
  busy: boolean
  onSave: (fields: ProductChanges) => void
  onCancel: () => void
}) {
  const [units, setUnits] = useState<UnitRow[]>(() => product?.units.map(unit => ({
    id: unit.name, name: unit.name, quantity: unit.base_quantity, confirmed: unit.confirmed,
  })) ?? [])
  const [error, setError] = useState('')

  function reconfirmUnits() {
    setUnits(rows => rows.map(row => ({ ...row, confirmed: false })))
  }

  function updateUnit(id: string, changes: Partial<UnitRow>) {
    setUnits(rows => rows.map(row => row.id === id ? { ...row, ...changes } : row))
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const data = new FormData(event.currentTarget)
    const name = field(data, 'name')
    const base = field(data, 'base')
    const precision = Number(data.get('precision'))
    const sku = field(data, 'sku')
    const barcode = field(data, 'barcode')
    const rawPrice = field(data, 'price')
    const price = rawPrice ? priceToPaisa(rawPrice) : null
    if (!name || !base || !validLength(name, 100) || !validLength(base, 32) || !validLength(sku, 64)) {
      setError('পণ্যের নাম, মূল একক ও SKU ঠিক করে দিন।')
      return
    }
    if (barcode && !/^[!-~]{1,64}$/.test(barcode)) {
      setError('বারকোডে ফাঁক ছাড়া সর্বোচ্চ ৬৪টি ইংরেজি অক্ষর, অঙ্ক বা চিহ্ন দিন।')
      return
    }
    if (price === undefined) {
      setError('সঠিক বিক্রয়মূল্য দিন। দশমিকের পর সর্বোচ্চ দুই অঙ্ক ব্যবহার করুন।')
      return
    }
    const conversions: ProductUnit[] = []
    for (const row of units) {
      const unit = row.name.normalize('NFC').trim()
      const quantity = unitQuantity(row.quantity, precision)
      if (!unit || !validLength(unit, 32) || !quantity || !row.confirmed) {
        setError('বিকল্প এককের নাম ও পরিমাণ ঠিক করে প্রতিটি রূপান্তর নিশ্চিত করুন।')
        return
      }
      conversions.push({ name: unit, base_quantity: quantity, confirmed: true })
    }
    setError('')
    onSave({
      name, base_unit: base, precision, units: conversions, sku: sku || null, barcode: barcode || null,
      selling_price_paisa: price, archived: data.get('archived') === 'on',
    })
  }

  return (
    <form onSubmit={submit}>
      {error && <p className="error" role="alert">{error}</p>}
      <fieldset className="catalog-fields" disabled={busy}>
        <div><label htmlFor="product-name">পণ্যের নাম</label><input id="product-name" name="name" required defaultValue={product?.name} /></div>
        <div><label htmlFor="product-base">মূল একক</label><input id="product-base" name="base" required
          defaultValue={product?.base_unit} placeholder="যেমন, পিস বা কেজি" onChange={reconfirmUnits} /></div>
        <div><label htmlFor="product-precision">পরিমাণের দশমিক ঘর</label><select id="product-precision" name="precision"
          defaultValue={product?.precision ?? 0} onChange={reconfirmUnits}>
          <option value="0">০ · পূর্ণ সংখ্যা</option><option value="1">১ ঘর</option>
          <option value="2">২ ঘর</option><option value="3">৩ ঘর</option>
        </select></div>
        <div><label htmlFor="product-price">মূল এককের বিক্রয়মূল্য (টাকা, ঐচ্ছিক)</label><input id="product-price" name="price"
          inputMode="decimal" defaultValue={priceInput(product?.selling_price_paisa ?? null)} /></div>
        <div><label htmlFor="product-sku">SKU (ঐচ্ছিক)</label><input id="product-sku" name="sku" defaultValue={product?.sku ?? ''} /></div>
        <div><label htmlFor="product-barcode">বারকোড (ঐচ্ছিক)</label><input id="product-barcode" name="barcode"
          defaultValue={product?.barcode ?? ''} /></div>
        <div className="catalog-wide">
          <h3>বিকল্প একক</h3>
          {units.map(row => (
            <div key={row.id} className="catalog-unit">
              <div><label htmlFor={'unit-name-' + row.id}>এককের নাম</label>
                <input id={'unit-name-' + row.id} value={row.name} placeholder="যেমন, বক্স" required
                  onChange={event => updateUnit(row.id, { name: event.target.value, confirmed: false })} /></div>
              <div><label htmlFor={'unit-quantity-' + row.id}>এক এককে মূল এককের পরিমাণ</label>
                <input id={'unit-quantity-' + row.id} inputMode="decimal" required value={row.quantity}
                  onChange={event => updateUnit(row.id, { quantity: event.target.value, confirmed: false })} /></div>
              <label className="catalog-check"><input type="checkbox" checked={row.confirmed}
                onChange={event => updateUnit(row.id, { confirmed: event.target.checked })} /> রূপান্তর নিশ্চিত করছি</label>
              <button type="button" className="secondary" onClick={() => setUnits(rows => rows.filter(item => item.id !== row.id))}>একক সরান</button>
            </div>
          ))}
          <button type="button" className="secondary" disabled={units.length >= 30}
            onClick={() => setUnits(rows => [...rows, { id: crypto.randomUUID(), name: '', quantity: '', confirmed: false }])}>
            বিকল্প একক যোগ করুন
          </button>
        </div>
        {product && <label className="catalog-check catalog-wide">
          <input type="checkbox" name="archived" defaultChecked={product.archived} /> আর্কাইভে রাখুন
        </label>}
        <div className="posting-actions catalog-wide">
          <button className="primary">{busy ? 'সংরক্ষণ হচ্ছে…' : 'পণ্য সংরক্ষণ করুন'}</button>
          <button type="button" className="secondary" onClick={onCancel}>ফিরে যান</button>
        </div>
      </fieldset>
    </form>
  )
}

export function SupplierForm({ busy, onSave, onCancel }: {
  busy: boolean
  onSave: (fields: SupplierFields) => void
  onCancel: () => void
}) {
  const [error, setError] = useState('')

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const data = new FormData(event.currentTarget)
    const name = field(data, 'name')
    const label = field(data, 'label')
    const phone = normalizeDigits(field(data, 'phone'))
    const terms = String(data.get('terms') ?? '').trim()
    const rawDays = normalizeDigits(field(data, 'days'))
    const days = rawDays ? Number(rawDays) : null
    if (!name || !validLength(name, 100) || !validLength(label, 100) || Array.from(terms).length > 200) {
      setError('নাম ও পরিচয় ১০০ অক্ষরের মধ্যে এবং শর্ত ২০০ অক্ষরের মধ্যে লিখুন।')
      return
    }
    if (phone && !/^\+?\d{7,15}$/.test(phone)) {
      setError('ফোন নম্বর ৭ থেকে ১৫ অঙ্কের হতে হবে। দেশের কোডের আগে + দিতে পারেন।')
      return
    }
    if (days !== null && (!/^\d+$/.test(rawDays) || days > 2_147_483_647)) {
      setError('সরবরাহের সময় পূর্ণ দিনে লিখুন।')
      return
    }
    setError('')
    onSave({ name, label: label || null, phone: phone || null, terms: terms || null, lead_time_days: days })
  }

  return (
    <form onSubmit={submit}>
      {error && <p className="error" role="alert">{error}</p>}
      <fieldset className="catalog-fields" disabled={busy}>
        <div><label htmlFor="supplier-name">সরবরাহকারীর নাম</label><input id="supplier-name" name="name" required /></div>
        <div><label htmlFor="supplier-label">পরিচয় (ঐচ্ছিক)</label><input id="supplier-label" name="label" /></div>
        <div><label htmlFor="supplier-phone">ফোন (ঐচ্ছিক)</label><input id="supplier-phone" name="phone" type="tel" /></div>
        <div><label htmlFor="supplier-days">সরবরাহের সময় (দিন, ঐচ্ছিক)</label><input id="supplier-days" name="days" inputMode="numeric" /></div>
        <div className="catalog-wide"><label htmlFor="supplier-terms">শর্ত (ঐচ্ছিক)</label><textarea id="supplier-terms" name="terms" rows={3} /></div>
        <div className="posting-actions catalog-wide">
          <button className="primary">{busy ? 'সংরক্ষণ হচ্ছে…' : 'সরবরাহকারী সংরক্ষণ করুন'}</button>
          <button type="button" className="secondary" onClick={onCancel}>ফিরে যান</button>
        </div>
      </fieldset>
    </form>
  )
}
