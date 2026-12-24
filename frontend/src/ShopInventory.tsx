import { useState } from 'react'
import type { FormEvent } from 'react'
import { jsonWithInteger, priceToPaisa, unitQuantity } from './catalog'
import { formatPaisa, normalizeDigits, todayInDhaka } from './customers'
import type { Page } from './customers'
import { useStockWrite } from './stock'
import type { StockItem, StockMovement } from './stock'
import { useLedgerPages } from './useLedgerPages'
import './stock.css'

type Access = { token: string; onExpired: () => void }
const kinds = {
  purchase_receipt: 'পণ্য গ্রহণ', sale: 'বিক্রি', sale_return: 'বিক্রির ফেরত', damaged_return: 'ক্ষতিগ্রস্ত পণ্য ফেরত',
  supplier_return: 'সরবরাহকারীকে ফেরত', opening: 'শুরুর মজুত', count: 'মজুত গণনা', damage: 'ক্ষতি',
}
const timestamp = new Intl.DateTimeFormat('bn-BD', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Dhaka', hourCycle: 'h23' })

function Loading({ pending, error, retry }: { pending: boolean; error: string; retry: () => void }) {
  return <>{pending && <p role="status">লোড হচ্ছে…</p>}{error && <>
    <p className="error" role="alert">{error}</p><button className="secondary" type="button" onClick={retry}>আবার লোড করুন</button>
  </>}</>
}

function Movements({ access, id }: { access: Access; id: string }) {
  const { page, pending, error, load } = useLedgerPages<Page<StockMovement>>(access, '/inventory/products/' + id + '/movements')
  return <>
    <h3>মজুতের ইতিহাস</h3>
    <Loading pending={pending} error={error} retry={() => load(null)} />
    {page?.items.length === 0 && <p className="hint">মজুতের কোনো চলাচল নেই।</p>}
    <ul className="ledger-entries">{page?.items.map(item => <li key={item.line_id}>
      <div><strong>{kinds[item.kind]}</strong><small>{item.business_date}</small>{item.reason && <span>{item.reason}</span>}</div>
      <div><strong>{item.quantity_delta}</strong><small>জানা মূল্য পরিবর্তন {formatPaisa(item.known_value_delta_paisa)}</small>
        {item.unknown_cost_quantity_delta !== '0' && <small>অজানা খরচের পরিমাণ পরিবর্তন {item.unknown_cost_quantity_delta}</small>}</div>
    </li>)}</ul>
    {page?.next_cursor && !error && <button className="secondary" type="button" disabled={pending} onClick={() => load(page.next_cursor)}>আরও ইতিহাস দেখুন</button>}
  </>
}

function StockDetails({ access, id, scope, onBusy, onChanged }: {
  access: Access; id: string; scope: string; onBusy: (value: boolean) => void; onChanged: () => void
}) {
  const { page, pending, error, load } = useLedgerPages<Page<StockItem>>(access, '/inventory/summary?product_id=' + id)
  const [editing, setEditing] = useState(false)
  const [kind, setKind] = useState<'opening' | 'count' | 'damage'>('count')
  const [issue, setIssue] = useState('')
  const [notice, setNotice] = useState('')
  const [revision, setRevision] = useState(0)
  const item = page?.items[0]
  const write = useStockWrite({
    ...access, scope: 'hishabai:stock:' + scope + ':' + id, path: '/inventory/adjustments', onBusy,
    onSaved: () => {
      setEditing(false); setNotice('মজুত সমন্বয় সংরক্ষণ হয়েছে।')
      setRevision(value => value + 1); load(null); onChanged()
    },
    onConflict: () => { setEditing(false); load(null); onChanged() },
  })
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!item || pending) return
    const data = new FormData(event.currentTarget)
    const raw = normalizeDigits(String(data.get('quantity') ?? '').trim())
    const quantity = kind === 'count' && /^0(?:\.0{1,3})?$/.test(raw) ? '0' : unitQuantity(raw, 3)
    const reason = String(data.get('reason') ?? '').trim()
    const rawCost = String(data.get('cost') ?? '').trim()
    const cost = rawCost ? priceToPaisa(rawCost) : null
    if (!quantity || cost === undefined || Array.from(reason).length < 3 || Array.from(reason).length > 200) {
      setIssue('পরিমাণ, মূল্য ও ৩ থেকে ২০০ অক্ষরের কারণ যাচাই করুন।')
      return
    }
    setIssue('')
    write.submit(jsonWithInteger({ product_id: id, kind, quantity, unit: item.base_unit, unit_version: item.unit_version,
      expected_version: item.stock_version, expected_business_date: todayInDhaka(), reason }, 'value_paisa', cost))
  }
  return <section className="ledger-panel">
    <Loading pending={pending} error={error} retry={() => load(null)} />
    {write.error && <p className="error" role="alert">{write.error}</p>}
    {notice && <p className="notice" role="status">{notice}</p>}
    {write.draft && <div className="notice">আগের সমন্বয় যাচাই করুন। <button type="button" className="secondary"
      disabled={write.busy || pending} onClick={write.retry}>আগের অনুরোধ আবার পাঠান</button></div>}
    {item && <>
      <h2>{item.name}</h2>
      <dl className="catalog-data">
        <div><dt>বিক্রয়যোগ্য মজুত</dt><dd>{item.sellable_quantity} {item.base_unit}</dd></div>
        <div><dt>আদেশে আসা বাকি</dt><dd>{item.open_order_quantity} {item.base_unit}</dd></div>
        <div><dt>খরচ জানা পরিমাণ</dt><dd>{item.known_cost_quantity}</dd></div>
        <div><dt>খরচ অজানা পরিমাণ</dt><dd>{item.unknown_cost_quantity}</dd></div>
        <div><dt>মজুতের জানা মূল্য</dt><dd>{formatPaisa(item.known_carrying_value_paisa)}</dd></div>
        <div><dt>মোট মজুত মূল্য</dt><dd>{item.carrying_value_paisa === null ? 'সম্পূর্ণ তথ্য নেই' : formatPaisa(item.carrying_value_paisa)}</dd></div>
      </dl>
      <p className="hint">হিসাব দেখা হয়েছে {page && <time dateTime={page.as_of}>{timestamp.format(new Date(page.as_of))}</time>} (ঢাকা)</p>
      {!editing && !item.archived && !write.draft && <button type="button" className="primary" disabled={pending || write.busy}
        onClick={() => { setNotice(''); setEditing(true) }}>মজুত সমন্বয় করুন</button>}
      {editing && !write.draft && <form className="stock-form" onSubmit={submit}>
        {issue && <p className="error" role="alert">{issue}</p>}
        <fieldset className="customer-fields" disabled={write.busy || pending}>
          <label>সমন্বয়ের ধরন <select value={kind} onChange={event => setKind(event.target.value as typeof kind)}>
            {item.stock_version === 0 && <option value="opening">শুরুর মজুত</option>}
            <option value="count">গণনায় পাওয়া মোট</option><option value="damage">ক্ষতিগ্রস্ত পণ্য</option>
          </select></label>
          <label>{kind === 'count' ? 'গণনায় পাওয়া মোট পরিমাণ' : 'পরিমাণ'} ({item.base_unit}) <input name="quantity" inputMode="decimal" required /></label>
          {kind !== 'damage' && <label>বাড়তি মজুতের মোট মূল্য (টাকা) <input name="cost" inputMode="decimal" />
            <small>খরচ অজানা হলে খালি রাখুন। নিশ্চিতভাবে বিনামূল্যে হলে ০ দিন।</small></label>}
          <label>কারণ <input name="reason" required /></label>
          <p className="hint">হিসাবের তারিখ {todayInDhaka()} (ঢাকা)।</p>
          <div className="posting-actions"><button className="primary">সমন্বয় সংরক্ষণ করুন</button>
            <button type="button" className="secondary" onClick={() => setEditing(false)}>ফিরে যান</button></div>
        </fieldset>
      </form>}
      <Movements key={revision} access={access} id={id} />
    </>}
  </section>
}

function StockList({ access, onPick, selected, busy }: { access: Access; onPick: (id: string) => void; selected?: string; busy: boolean }) {
  const { page, pending, error, load } = useLedgerPages<Page<StockItem>>(access, '/inventory/summary')
  return <section className="ledger-panel">
    <h2>পণ্যের মজুত</h2>
    <Loading pending={pending} error={error} retry={() => load(null)} />
    {page?.items.length === 0 && <p className="hint">কোনো পণ্য নেই।</p>}
    <ul className="customer-list">{page?.items.map(item => <li key={item.product_id}>
      <button type="button" disabled={busy} aria-pressed={selected === item.product_id} onClick={() => onPick(item.product_id)}>
        <strong>{item.name}</strong><span>{item.sellable_quantity} {item.base_unit}</span>
      </button></li>)}</ul>
    {page?.next_cursor && !error && <button type="button" className="secondary" disabled={pending}
      onClick={() => load(page.next_cursor)}>আরও পণ্য দেখুন</button>}
  </section>
}

export default function ShopInventory({ token, onExpired, scope, onBusy }: Access & {
  scope: string; onBusy: (busy: boolean) => void
}) {
  const [selected, setSelected] = useState<string>()
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)
  const access = { token, onExpired }
  return <div className="catalog-grid" data-record-open={Boolean(selected)}>
    <div className="catalog-list"><StockList key={revision} access={access} selected={selected} busy={busy} onPick={setSelected} /></div>
    {selected && <div className="catalog catalog-detail">
      <button type="button" className="secondary catalog-back" disabled={busy} onClick={() => setSelected(undefined)}>তালিকায় ফিরুন</button>
      <StockDetails key={selected} access={access} id={selected} scope={scope}
        onBusy={value => { setBusy(value); onBusy(value) }} onChanged={() => setRevision(value => value + 1)} />
    </div>}
  </div>
}
