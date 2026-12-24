import { useEffect, useRef, useState } from 'react'
import { ApiError } from './auth'
import { createPending, createProduct, createSupplier, readProduct, updateProduct } from './catalog'
import type { CatalogKind, Product, ProductFields, Supplier } from './catalog'
import { ProductForm, SupplierForm } from './CatalogForms'
import { formatPaisa } from './customers'
import type { Page } from './customers'
import { message, useLedgerPages } from './useLedgerPages'
import SupplierLedger from './SupplierLedger'
import './catalog.css'

type RecordView = Product | Supplier
type Access = { token: string; onExpired: () => void }
type UpdateFields = ProductFields & { archived: boolean }

const labels = { products: 'পণ্য', suppliers: 'সরবরাহকারী' }
const number = new Intl.NumberFormat('bn-BD')

function isProduct(record: RecordView): record is Product {
  return 'base_unit' in record
}

function CatalogList({ access, kind, query, archived, disabled, selected, onSelect }: {
  access: Access
  kind: CatalogKind
  query: string
  archived: boolean
  disabled: boolean
  selected?: string
  onSelect: (record: RecordView) => void
}) {
  const params = new URLSearchParams()
  if (query) params.set('q', query)
  if (kind === 'products' && archived) params.set('archived', 'true')
  const { page, pending, error, load } = useLedgerPages<Page<RecordView>>(access, '/' + kind + '?' + params)
  return (
    <div aria-busy={pending}>
      {page?.items.length === 0 && <p className="ledger-empty">কোনো {labels[kind]} পাওয়া যায়নি।</p>}
      {page && page.items.length > 0 && (
        <ul className="customer-list">
          {page.items.map(record => (
            <li key={record.id}>
              <button type="button" disabled={disabled} aria-pressed={record.id === selected} onClick={() => onSelect(record)}>
                <span><strong>{record.name}</strong><small>{isProduct(record) ? record.base_unit : record.label}</small></span>
                {isProduct(record)
                  ? <span className="ledger-money">{record.selling_price_paisa === null ? 'মূল্য নেই' : formatPaisa(record.selling_price_paisa)}</span>
                  : record.phone && <small dir="ltr">{record.phone}</small>}
              </button>
            </li>
          ))}
        </ul>
      )}
      {pending && <p role="status">তালিকা লোড হচ্ছে…</p>}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="ledger-controls">
        {error && <button type="button" className="secondary" onClick={() => load(null)}>তালিকা আবার লোড করুন</button>}
        {!error && page?.next_cursor && <button type="button" className="secondary" disabled={pending}
          onClick={() => load(page.next_cursor)}>আরও দেখুন</button>}
      </div>
    </div>
  )
}

function RecordDetails({ record, onEdit, disabled }: { record: RecordView; onEdit: () => void; disabled: boolean }) {
  return (
    <>
      <div className="catalog-heading"><h2>{record.name}</h2>
        {isProduct(record) && <button type="button" className="secondary" disabled={disabled} onClick={onEdit}>পণ্য সম্পাদনা করুন</button>}
      </div>
      {isProduct(record) ? (
        <>
          <dl className="catalog-data">
            <div><dt>মূল একক</dt><dd>{record.base_unit}</dd></div>
            <div><dt>দশমিক ঘর</dt><dd>{number.format(record.precision)}</dd></div>
            <div><dt>বিক্রয়মূল্য</dt><dd>{record.selling_price_paisa === null ? 'দেওয়া হয়নি' : formatPaisa(record.selling_price_paisa)}</dd></div>
            <div><dt>অবস্থা</dt><dd>{record.archived ? 'আর্কাইভ' : 'সক্রিয়'}</dd></div>
            {record.sku && <div><dt>SKU</dt><dd>{record.sku}</dd></div>}
            {record.barcode && <div><dt>বারকোড</dt><dd>{record.barcode}</dd></div>}
          </dl>
          {record.units.length > 0 && (
            <div className="catalog-conversions">
              <h3>বিকল্প একক</h3>
              <ul>{record.units.map(unit => <li key={unit.name}>
                ১ {unit.name} = {unit.base_quantity.replace(/\d/g, digit => '০১২৩৪৫৬৭৮৯'[Number(digit)])} {record.base_unit}
              </li>)}</ul>
            </div>
          )}
        </>
      ) : (
        <dl className="catalog-data">
          <div><dt>পরিচয়</dt><dd>{record.label ?? 'দেওয়া হয়নি'}</dd></div>
          <div><dt>ফোন</dt><dd>{record.phone ? <a href={'tel:' + record.phone} dir="ltr">{record.phone}</a> : 'দেওয়া হয়নি'}</dd></div>
          <div><dt>সরবরাহের সময়</dt><dd>{record.lead_time_days === null ? 'দেওয়া হয়নি' : number.format(record.lead_time_days) + ' দিন'}</dd></div>
          <div><dt>শর্ত</dt><dd>{record.terms ?? 'দেওয়া হয়নি'}</dd></div>
        </dl>
      )}
    </>
  )
}

function productChanges(before: Product, after: UpdateFields) {
  const changes: Partial<UpdateFields> = {}
  function compare<K extends keyof UpdateFields>(key: K) {
    if (before[key] !== after[key]) changes[key] = after[key]
  }
  compare('name')
  compare('base_unit')
  compare('precision')
  compare('sku')
  compare('barcode')
  compare('selling_price_paisa')
  compare('archived')
  if (changes.base_unit !== undefined || JSON.stringify(before.units) !== JSON.stringify(after.units)) {
    changes.units = after.units
  }
  return changes
}

export default function ShopCatalog({ token, onExpired, scope, onBusy }: Access & {
  scope: string
  onBusy: (busy: boolean) => void
}) {
  const access = { token, onExpired }
  const [kind, setKind] = useState<CatalogKind>('products')
  const [query, setQuery] = useState('')
  const [archived, setArchived] = useState(false)
  const [record, setRecord] = useState<RecordView>()
  const [editing, setEditing] = useState(false)
  const [creating, setCreating] = useState(false)
  const [loading, setLoading] = useState(false)
  const [pending, setPending] = useState(false)
  const [paying, setPaying] = useState(false)
  const [revision, setRevision] = useState(0)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [needsRefresh, setNeedsRefresh] = useState(false)
  const inFlight = useRef(false)
  const detail = useRef<HTMLDivElement>(null)
  const search = useRef<HTMLInputElement>(null)
  const read = useRef<AbortController>(null)
  const selected = record?.id
  const showingDetail = Boolean(record || creating)

  useEffect(() => () => read.current?.abort(), [])
  useEffect(() => {
    if (showingDetail) detail.current?.focus()
  }, [creating, selected, showingDetail])

  function resetSelection() {
    read.current?.abort()
    setLoading(false)
    setRecord(undefined)
    setEditing(false)
    setCreating(false)
    setNeedsRefresh(false)
    setError('')
    setNotice('')
  }

  function selectKind(next: CatalogKind) {
    if (next === kind || inFlight.current) return
    resetSelection()
    setKind(next)
    setQuery('')
    setArchived(false)
  }

  function open(item: RecordView, fresh = false) {
    if (inFlight.current) return
    resetSelection()
    setRecord(item)
    if (!isProduct(item)) return
    const controller = new AbortController()
    read.current = controller
    setLoading(true)
    void readProduct(token, item.id, controller.signal).then(latest => {
      if (controller.signal.aborted) return
      setRecord(latest)
      if (fresh) setRevision(value => value + 1)
    }).catch(failure => {
      if (controller.signal.aborted) return
      if (failure instanceof ApiError && failure.status === 401) onExpired()
      else {
        setError(message(failure))
        setNeedsRefresh(true)
      }
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false)
    })
  }

  async function save(operation: () => Promise<RecordView>) {
    if (inFlight.current) return
    inFlight.current = true
    setPending(true)
    onBusy(true)
    setError('')
    setNotice('')
    try {
      const saved = await operation()
      setRecord(saved)
      setCreating(false)
      setEditing(false)
      setNeedsRefresh(false)
      setQuery('')
      if (isProduct(saved)) setArchived(saved.archived)
      setRevision(value => value + 1)
      setNotice(labels[kind] + ' সংরক্ষণ হয়েছে।')
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onExpired()
      else {
        setError(message(failure))
        if (editing && (!(failure instanceof ApiError) || failure.status >= 500 || failure.code === 'VERSION_CONFLICT')) {
          setNeedsRefresh(true)
        }
      }
    } finally {
      setPending(false)
      onBusy(false)
      inFlight.current = false
    }
  }

  function saveProduct(fields: UpdateFields) {
    const { archived: _archived, ...createFields } = fields
    if (!record || !isProduct(record)) {
      void save(() => createProduct(token, scope, createFields))
      return
    }
    const changes = productChanges(record, fields)
    if (!Object.keys(changes).length) {
      setError('সংরক্ষণ করার মতো কোনো পরিবর্তন নেই।')
      return
    }
    void save(() => updateProduct(token, record, changes))
  }

  function back() {
    if (pending) return
    resetSelection()
    requestAnimationFrame(() => search.current?.focus())
  }

  return (
    <div className="catalog">
      <div className="catalog-tabs" aria-label="ক্যাটালগের ধরন" role="group">
        {(['products', 'suppliers'] as const).map(section => <button key={section} type="button"
          className="secondary" aria-pressed={kind === section} disabled={pending || paying}
          onClick={() => selectKind(section)}>{labels[section]}</button>)}
      </div>
      {notice && <p className="notice" role="status">{notice}</p>}
      <div className="catalog-grid" data-record-open={showingDetail}>
        <section className="ledger-panel catalog-list" aria-labelledby="catalog-list-title">
          <div className="catalog-heading">
            <h2 id="catalog-list-title">{labels[kind]} তালিকা</h2>
            <button type="button" className="primary" disabled={pending || paying || creating} onClick={() => {
              resetSelection()
              setCreating(true)
            }}>{labels[kind]} যোগ করুন</button>
          </div>
          <form key={kind + ':' + query} role="search" className="customer-search" onSubmit={event => {
            event.preventDefault()
            setQuery(String(new FormData(event.currentTarget).get('query') ?? '').trim())
          }}>
            <input ref={search} name="query" type="search" aria-label={labels[kind] + ' খুঁজুন'}
              placeholder={kind === 'products' ? 'নাম, SKU বা বারকোড' : 'নাম দিয়ে খুঁজুন'} defaultValue={query} maxLength={100} />
            <button className="secondary">খুঁজুন</button>
          </form>
          {kind === 'products' && <div className="workspace-filters" role="group" aria-label="পণ্যের অবস্থা">
            <button type="button" aria-pressed={!archived} disabled={pending} onClick={() => setArchived(false)}>সক্রিয়</button>
            <button type="button" aria-pressed={archived} disabled={pending} onClick={() => setArchived(true)}>আর্কাইভ</button>
          </div>}
          <CatalogList key={[kind, query, archived, revision].join(':')} access={access} kind={kind} query={query}
            archived={archived} selected={selected} disabled={pending || paying} onSelect={open} />
        </section>
        <div className="catalog-detail" ref={detail} tabIndex={-1} role="group" aria-label={labels[kind] + ' বিস্তারিত'}>
          {showingDetail && <button type="button" className="secondary catalog-back" disabled={pending || paying} onClick={back}>তালিকায় ফিরুন</button>}
          <section className="ledger-panel">
            {error && <p role="alert" className="error">{error}</p>}
            {loading && <p role="status">সর্বশেষ তথ্য লোড হচ্ছে…</p>}
            {needsRefresh && record && <button className="secondary" type="button" disabled={loading || pending}
              onClick={() => open(record, true)}>সর্বশেষ তথ্য দেখুন</button>}
            {(creating || editing) && <h2>{creating ? 'নতুন ' + labels[kind] : 'পণ্য সম্পাদনা'}</h2>}
            {creating && createPending(scope, kind) && <p className="notice" role="status">আগের সংরক্ষণ যাচাই করতে একই তথ্য দিয়ে আবার পাঠান।</p>}
            {(creating || editing) && kind === 'products' && <ProductForm
              key={record && isProduct(record) ? record.id + ':' + record.version : 'new'}
              product={record && isProduct(record) ? record : undefined} busy={pending || needsRefresh}
              onSave={saveProduct} onCancel={creating ? back : () => { setEditing(false); setError('') }} />}
            {creating && kind === 'suppliers' && <SupplierForm busy={pending} onCancel={back}
              onSave={fields => void save(() => createSupplier(token, scope, fields))} />}
            {record && !creating && !editing && <RecordDetails record={record} disabled={loading || needsRefresh}
              onEdit={() => { setEditing(true); setError('') }} />}
            {record && !isProduct(record) && !creating && !editing && <SupplierLedger key={record.id}
              token={token} scope={scope} supplierId={record.id} onExpired={onExpired} onBusy={busy => {
                setPaying(busy)
                onBusy(busy)
              }} />}
            {!showingDetail && <p className="ledger-empty">বিস্তারিত দেখতে তালিকা থেকে একটি রেকর্ড বাছুন।</p>}
          </section>
        </div>
      </div>
    </div>
  )
}
