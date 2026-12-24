import { useState } from 'react'
import type { FormEvent } from 'react'
import { jsonWithInteger, priceToPaisa, unitQuantity } from './catalog'
import type { Product } from './catalog'
import { formatPaisa, todayInDhaka } from './customers'
import type { Page } from './customers'
import { Picker } from './PurchaseForms'
import { paymentMethods } from './sales'
import type { StockMovement } from './stock'
import { useStockWrite } from './stock'
import type { SupplierTransaction } from './supplierPayments'
import { useLedgerPages } from './useLedgerPages'
import './stock.css'

type Access = { token: string; onExpired: () => void }
type ReceiptLine = StockMovement & { productName: string }

function SourceLines({ access, receipt, product, chosen, busy, onPick }: {
  access: Access; receipt: string; product: Product; chosen: ReceiptLine[]; busy: boolean; onPick: (line: ReceiptLine) => void
}) {
  const { page, pending, error, load } = useLedgerPages<Page<StockMovement>>(access, '/inventory/products/' + product.id + '/movements')
  const lines = page?.items.filter(item => item.kind === 'purchase_receipt' && item.source_id === receipt) ?? []
  return <div>
    <strong>{product.name}</strong>
    {pending && <p role="status">মজুত চলাচল লোড হচ্ছে…</p>}
    {error && <><p className="error" role="alert">{error}</p><button type="button" className="secondary" onClick={() => load(null)}>আবার লোড করুন</button></>}
    {page && !lines.length && <p className="hint">এই পৃষ্ঠায় চালানের লাইন পাওয়া যায়নি।</p>}
    <ul className="purchase-options">{lines.map(line => <li key={line.line_id}>
      <button className="secondary" type="button" disabled={busy || chosen.length >= 25 || chosen.some(item => item.line_id === line.line_id)}
        onClick={() => onPick({ ...line, productName: product.name })}>
        লাইন {line.line_id.slice(0, 8)} · মূল এককে {line.quantity_delta} · {formatPaisa(line.known_value_delta_paisa)}
      </button></li>)}</ul>
    {page?.next_cursor && !error && <button type="button" className="secondary" disabled={busy || pending}
      onClick={() => load(page.next_cursor)}>আরও মজুত চলাচল দেখুন</button>}
  </div>
}

export default function SupplierReturn({ access, scope, receipt, onBusy, onClose, onChanged }: {
  access: Access; scope: string; receipt: SupplierTransaction; onBusy: (busy: boolean) => void
  onClose: () => void; onChanged: (notice: string) => void
}) {
  const [product, setProduct] = useState<Product>()
  const [archived, setArchived] = useState(false)
  const [lines, setLines] = useState<ReceiptLine[]>([])
  const [issue, setIssue] = useState('')
  const [stale, setStale] = useState(false)
  const write = useStockWrite<{ payable_credit_paisa: bigint; refund_paisa: bigint }>({
    ...access, scope: 'hishabai:supplier-return:' + scope + ':' + receipt.id, onBusy,
    path: '/purchase-receipts/' + receipt.id + '/returns',
    onSaved: result => onChanged('ফেরত সংরক্ষিত হয়েছে। পাওনা কমেছে ' + formatPaisa(result.payable_credit_paisa)
      + ', ফেরত পেয়েছেন ' + formatPaisa(result.refund_paisa) + '।'),
    onConflict: () => setStale(true),
  })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const reason = String(data.get('reason') ?? '').trim()
    const refundText = String(data.get('refund') ?? '').trim()
    const refund = refundText ? priceToPaisa(refundText) : 0n
    const allocations = lines.map(line => ({
      original_line_id: line.line_id, quantity: unitQuantity(String(data.get(line.line_id) ?? ''), 3),
    }))
    if (!allocations.length || allocations.some(line => !line.quantity) || refund === undefined
      || (refund > 0n && !data.has('confirmed'))
      || Array.from(reason).length < 3 || Array.from(reason).length > 200) {
      setIssue('পরিমাণ, কারণ এবং প্রযোজ্য হলে ফেরত পাওয়া টাকা নিশ্চিত করুন।')
      return
    }
    setIssue('')
    const base = JSON.stringify({ lines: allocations, expected_version: receipt.version ?? 1,
      expected_business_date: todayInDhaka(), reason })
    const movement = refund === 0n ? 'null' : jsonWithInteger({ method: data.get('method'), confirmed: true }, 'amount_paisa', refund)
    write.submit(base.slice(0, -1) + ',"refund":' + movement + '}')
  }

  return <section className="supplier-return-panel">
    <h4>সরবরাহকারীকে ফেরত · {receipt.invoice_ref ?? receipt.id.slice(0, 8)}</h4>
    {write.error && <p className="error" role="alert">{write.error}</p>}
    {issue && <p className="error" role="alert">{issue}</p>}
    {write.draft ? <div className="notice">আগের ফেরত যাচাই করুন। <button className="secondary" type="button"
      disabled={write.busy} onClick={write.retry}>আগের ফেরত আবার পাঠান</button></div> : stale
      ? <button className="secondary" type="button" disabled={write.busy} onClick={() => onChanged('খাতা আবার লোড হচ্ছে। সর্বশেষ চালান থেকে ফেরত দিন।')}>খাতা হালনাগাদ করুন</button>
      : <>
        <label className="catalog-check"><input type="checkbox" checked={archived} disabled={write.busy}
          onChange={event => setArchived(event.target.checked)} /> আর্কাইভ করা পণ্য খুঁজুন</label>
        <Picker<Product> access={access} kind="products" archived={archived} disabled={write.busy} onPick={setProduct} />
        {product && <SourceLines key={product.id} access={access} receipt={receipt.id} product={product} chosen={lines}
          busy={write.busy} onPick={line => setLines(current => [...current, line])} />}
        <form className="stock-form" onSubmit={submit}>
          <fieldset className="customer-fields" disabled={write.busy}>
            {lines.map(line => <div className="purchase-fields" key={line.line_id}>
              <label>{line.productName} · {line.line_id.slice(0, 8)}<small>পরিমাণ মূল ক্রয় আদেশে ব্যবহৃত এককে লিখুন।</small>
                <input name={line.line_id} inputMode="decimal" required /></label>
              <button type="button" className="secondary" onClick={() => setLines(current => current.filter(item => item.line_id !== line.line_id))}>লাইন সরান</button>
            </div>)}
            <label>ফেরত পাওয়া টাকা (প্রযোজ্য হলে)<input name="refund" inputMode="decimal" /></label>
            <label>ফেরত টাকার মাধ্যম <select name="method">{Object.entries(paymentMethods).map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select></label>
            <label className="catalog-check"><input type="checkbox" name="confirmed" /> টাকা ফেরত পেয়েছি</label>
            <label>কারণ <input name="reason" required /></label>
            <p className="hint">হিসাবের তারিখ {todayInDhaka()} (ঢাকা)।</p>
            <div><button className="primary" disabled={!lines.length}>সরবরাহকারী ফেরত সংরক্ষণ করুন</button></div>
          </fieldset>
        </form>
      </>}
    <button className="secondary" type="button" disabled={write.busy} onClick={onClose}>ফিরে যান</button>
  </section>
}
