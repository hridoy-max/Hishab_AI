import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError } from './auth'
import type { Identity } from './auth'
import { addCustomer, formatPaisa, normalizeDigits, parsePaisa, todayInDhaka } from './customers'
import type { Customer, Entry, LedgerPage, NewCustomer, Page, PostingKind } from './customers'
import CustomerPosting from './CustomerPosting'
import EntryCorrection from './EntryCorrection'
import { correctionStorageKey, readCorrectionDraft } from './corrections'
import ShopReports from './ShopReports'
import ShopCatalog from './ShopCatalog'
import ShopPurchases from './ShopPurchases'
import ShopSales from './ShopSales'
import ShopInventory from './ShopInventory'
import { message, useLedgerPages } from './useLedgerPages'
import './workspace.css'

interface Access {
  token: string
  onExpired: () => void
}


const entryNames: Record<string, string> = {
  opening: 'শুরুর বাকি',
  credit_sale: 'বাকিতে বিক্রি',
  collection: 'বাকি আদায়',
  debit_adjustment: 'বাকি বৃদ্ধি',
  credit_adjustment: 'বাকি হ্রাস',
  cash_sales: 'নগদ বিক্রি',
  expense: 'খরচ',
}

const ledgerTimestamp = new Intl.DateTimeFormat('bn-BD', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Dhaka', hourCycle: 'h23',
})

function CustomerList({ access, query, archived, selected, onSelect }: {
  access: Access
  query: string
  archived: boolean
  selected: string | undefined
  onSelect: (id: string) => void
}) {
  const params = new URLSearchParams({ archived: String(archived) })
  if (query) params.set('q', query)
  const { page, pending, error, load } = useLedgerPages<Page<Customer>>(access, '/customers?' + params)
  return (
    <div aria-busy={pending}>
      {page && page.items.length === 0 && <p className="ledger-empty">{query
        ? 'এই নামে কোনো গ্রাহক পাওয়া যায়নি।'
        : archived ? 'আর্কাইভে কোনো গ্রাহক নেই।' : 'এখনো কোনো গ্রাহক যোগ হয়নি।'}</p>}
      {page && page.items.length > 0 && (
        <ul className="customer-list">
          {page.items.map(customer => (
            <li key={customer.id}>
              <button type="button" aria-pressed={selected === customer.id} onClick={() => onSelect(customer.id)}>
                <span>
                  <strong>{customer.name}</strong>
                  {customer.phone_last4 && <small>ফোনের শেষ ৪ সংখ্যা · {customer.phone_last4}</small>}
                </span>
                <span className="customer-list-due">
                  <small>বাকি</small>
                  <span className="ledger-money">{formatPaisa(customer.balance_paisa)}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {pending && <p role="status">গ্রাহক তালিকা লোড হচ্ছে…</p>}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="ledger-controls">
        {error && <button className="secondary" onClick={() => load(null)}>তালিকা আবার লোড করুন</button>}
        {!error && page?.next_cursor && <button className="secondary" disabled={pending} onClick={() => load(page.next_cursor)}>আরও গ্রাহক দেখুন</button>}
      </div>
    </div>
  )
}

function CustomerHistory({ access, id, scope, onPosting, onPosted, onCorrected, onRefresh, disabled }: {
  access: Access
  id: string
  scope: string
  onPosting: (busy: boolean) => void
  onPosted: (kind: PostingKind) => void
  onCorrected: () => void
  onRefresh: () => void
  disabled: boolean
}) {
  const { page, pending, error, load } = useLedgerPages<LedgerPage>(access, '/customers/' + id + '/ledger')
  const storageKey = correctionStorageKey(scope, id)
  const [entryId, setEntryId] = useState(() => readCorrectionDraft(storageKey)?.entryId)
  const recoveryEntry = !entryId ? readCorrectionDraft(storageKey)?.entryId : undefined
  const [writing, setWriting] = useState(false)
  const entryButtons = useRef<HTMLUListElement>(null)

  function writeBusy(busy: boolean) {
    setWriting(busy)
    onPosting(busy)
  }

  function viewEntry(id: string) {
    setEntryId(readCorrectionDraft(storageKey)?.entryId ?? id)
  }

  function closeEntry() {
    const previousId = entryId
    setEntryId(undefined)
    requestAnimationFrame(() => {
      entryButtons.current?.querySelector<HTMLButtonElement>(
        '[data-entry-id="' + CSS.escape(previousId ?? '') + '"]',
      )?.focus()
    })
  }

  return (
    <section className="ledger-panel ledger-history" aria-label="গ্রাহকের লেনদেন" aria-busy={pending}>
      {page && (
        <>
          <div className="ledger-summary">
            <div>
              <h2>{page.customer.name}</h2>
              {page.customer.phone_last4 && <small>ফোনের শেষ ৪ সংখ্যা · {page.customer.phone_last4}</small>}
            </div>
            <div className="ledger-balance">
              <span>বর্তমান বাকি</span>
              <strong className="ledger-money">{formatPaisa(page.balance_paisa)}</strong>
            </div>
          </div>
          <CustomerPosting token={access.token} scope={scope} customer={page.customer}
            disabled={disabled || writing} onBusy={writeBusy} onPosted={onPosted} onExpired={access.onExpired} />
          <div className="ledger-history-heading">
            <h3>লেনদেন</h3>
            <small>হিসাব দেখা হয়েছে <time dateTime={page.as_of}>{ledgerTimestamp.format(new Date(page.as_of))}</time></small>
          </div>
          {page.items.length === 0 && <p className="ledger-empty">এই গ্রাহকের কোনো লেনদেন নেই।</p>}
          <ul className="ledger-entries" ref={entryButtons}>
            {page.items.map(entry => (
              <li key={entry.id}>
                <div>
                  <strong>{entryNames[entry.kind] ?? entry.kind}</strong>
                  <small><time dateTime={entry.business_date}>{normalizeDateDigits(entry.business_date)}</time>
                    {entry.voided ? ' · বাতিল' : entry.version > 1 ? ' · সংশোধিত' : ''}
                  </small>
                  {entry.note && <span>{entry.note}</span>}
                </div>
                <div className="ledger-entry-actions">
                  <span className="ledger-money">{entry.voided ? 'বাতিল' : formatPaisa(entry.amount_paisa)}</span>
                  <button type="button" className="secondary" data-entry-id={entry.id}
                    aria-label={'বিস্তারিত: ' + describeEntry(entry)} aria-pressed={entryId === entry.id}
                    disabled={disabled || writing} onClick={() => viewEntry(entry.id)}>বিস্তারিত</button>
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
      {pending && <p role="status">হিসাব লোড হচ্ছে…</p>}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="ledger-controls">
        {error && <button className="secondary" onClick={() => load(null)}>হিসাব আবার লোড করুন</button>}
        {!error && page?.next_cursor && <button className="secondary" disabled={pending} onClick={() => load(page.next_cursor)}>আরও লেনদেন দেখুন</button>}
        {recoveryEntry && <button className="secondary" disabled={writing} onClick={() => viewEntry(recoveryEntry)}>অসম্পূর্ণ অনুমোদন দেখুন</button>}
      </div>
      {entryId && page && <EntryCorrection key={entryId} token={access.token} id={entryId} entries={page.items}
        archived={page.customer.archived} storageKey={storageKey} describe={describeEntry}
        disabled={disabled || writing} onBusy={writeBusy} onExpired={access.onExpired}
        onComplete={onCorrected} onRefresh={onRefresh} onClose={closeEntry} />}
    </section>
  )
}

function describeEntry(entry: Entry) {
  return (entryNames[entry.kind] ?? entry.kind) + ' · ' + normalizeDateDigits(entry.business_date) + ' · ' + formatPaisa(entry.amount_paisa)
}

function normalizeDateDigits(date: string) {
  return date.replace(/\d/g, digit => '০১২৩৪৫৬৭৮৯'[Number(digit)])
}

export default function CustomerWorkspace({ token, shop, userId, onExpired, onLogout, logoutPending, logoutError }: Access & {
  shop: NonNullable<Identity['shop']>
  userId: string
  onLogout: () => void
  logoutPending: boolean
  logoutError: string
}) {
  const access = { token, onExpired }
  const attempts = useRef(new Map<string, string>())
  const [query, setQuery] = useState('')
  const [view, setView] = useState<'ledger' | 'reports' | 'catalog' | 'purchases' | 'sales' | 'inventory'>('ledger')
  const [purchasesOpened, setPurchasesOpened] = useState(false)
  const [archived, setArchived] = useState(false)
  const [selected, setSelected] = useState<string>()
  const [creating, setCreating] = useState(false)
  const [pending, setPending] = useState(false)
  const [posting, setPosting] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [revision, setRevision] = useState(0)
  const [businessDate, setBusinessDate] = useState(todayInDhaka)
  const detail = useRef<HTMLDivElement>(null)
  const searchInput = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (view === 'ledger' && (creating || selected)) detail.current?.focus()
  }, [creating, selected, revision, view])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending || logoutPending) return
    setError('')
    const data = new FormData(event.currentTarget)
    const name = String(data.get('name') ?? '').normalize('NFC').trim()
    const phone = normalizeDigits(String(data.get('phone') ?? '')).trim()
    const due = parsePaisa(String(data.get('due') ?? ''))
    if (!name || Array.from(name).length > 100) {
      setError('গ্রাহকের নাম ১ থেকে ১০০ অক্ষরের মধ্যে দিন।')
      return
    }
    if (phone && !/^\+?\d{7,15}$/.test(phone)) {
      setError('ফোন নম্বর ৭ থেকে ১৫ অঙ্কের হতে হবে। দেশের কোডের আগে + দিতে পারেন।')
      return
    }
    if (due === null) {
      setError('শুরুর বাকি ০ থেকে ১০,০০,০০০ টাকার মধ্যে দিন। দশমিকের পর সর্বোচ্চ ২ অঙ্ক দিন।')
      return
    }

    const body: NewCustomer = { name }
    if (phone) body.phone = phone
    if (due > 0) {
      body.opening_due_paisa = due
      body.expected_business_date = businessDate
    }
    const fingerprint = JSON.stringify(body)
    const key = attempts.current.get(fingerprint) ?? crypto.randomUUID()
    attempts.current.set(fingerprint, key)
    setPending(true)
    try {
      const customer = await addCustomer(token, body, key)
      attempts.current.delete(fingerprint)
      setCreating(false)
      setArchived(false)
      setQuery('')
      setSelected(customer.id)
      setRevision(value => value + 1)
      setNotice('গ্রাহক যোগ হয়েছে।')
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onExpired()
      else {
        if (failure instanceof ApiError && failure.code === 'BUSINESS_DATE_CHANGED') setBusinessDate(todayInDhaka())
        setError(message(failure))
      }
    } finally {
      setPending(false)
    }
  }

  function select(id: string) {
    setCreating(false)
    setNotice('')
    setSelected(id)
  }

  function returnToList() {
    setCreating(false)
    setSelected(undefined)
    requestAnimationFrame(() => searchInput.current?.focus())
  }

  function changeArchiveFilter(next: boolean) {
    setArchived(next)
    setSelected(undefined)
    setNotice('')
  }

  function posted(kind: PostingKind) {
    setNotice(kind === 'credit_sale' ? 'বাকিতে বিক্রি সংরক্ষিত হয়েছে।' : 'বাকি আদায় সংরক্ষিত হয়েছে।')
    setRevision(value => value + 1)
  }

  function corrected() {
    setNotice('লেনদেনের সংশোধন সংরক্ষিত হয়েছে।')
    setRevision(value => value + 1)
  }

  function openCustomerReport(id: string, archivedCustomer: boolean) {
    setArchived(archivedCustomer)
    setQuery('')
    select(id)
    setRevision(value => value + 1)
    setView('ledger')
  }

  return (
    <main className="workspace" data-detail-open={view === 'ledger' && (creating || selected !== undefined)}>
      <header className="workspace-header">
        <div className="workspace-identity">
          <span className="brand" lang="en"><span className="brand-mark" lang="bn" aria-hidden="true">৳</span>HishabAI</span>
          <div className="workspace-shop"><strong>{shop.name}</strong><small>{shop.currency} · {shop.timezone}</small></div>
        </div>
        <button className="secondary" disabled={logoutPending || pending || posting} onClick={onLogout}>{logoutPending ? 'লগআউট হচ্ছে…' : 'লগআউট করুন'}</button>
      </header>
      <nav className="workspace-nav" aria-label="দোকানের পেজ">
        <button type="button" className="secondary" aria-current={view === 'ledger' ? 'page' : undefined}
          disabled={posting || pending || logoutPending} onClick={() => setView('ledger')}>গ্রাহকের খাতা</button>
        <button type="button" className="secondary" aria-current={view === 'reports' ? 'page' : undefined}
          disabled={posting || pending || logoutPending} onClick={() => setView('reports')}>রিপোর্ট</button>
        <button type="button" className="secondary" aria-current={view === 'catalog' ? 'page' : undefined}
          disabled={posting || pending || logoutPending} onClick={() => setView('catalog')}>পণ্য ও সরবরাহকারী</button>
        <button type="button" className="secondary" aria-current={view === 'purchases' ? 'page' : undefined}
          disabled={posting || pending || logoutPending} onClick={() => {
            setPurchasesOpened(true)
            setView('purchases')
          }}>ক্রয়</button>
        <button type="button" className="secondary" aria-current={view === 'sales' ? 'page' : undefined}
          disabled={posting || pending || logoutPending} onClick={() => setView('sales')}>বিক্রি</button>
        <button type="button" className="secondary" aria-current={view === 'inventory' ? 'page' : undefined}
          disabled={posting || pending || logoutPending} onClick={() => setView('inventory')}>মজুত</button>
      </nav>
      {logoutError && <p className="error" role="alert">{logoutError}</p>}
      {view === 'reports' && <>
        <div className="workspace-title"><h1>রিপোর্ট</h1></div>
        <ShopReports token={token} onExpired={onExpired} onCustomer={openCustomerReport} />
      </>}
      {view === 'catalog' && <>
        <div className="workspace-title"><h1>পণ্য ও সরবরাহকারী</h1></div>
        <ShopCatalog token={token} onExpired={onExpired} scope={userId + ':' + shop.id} onBusy={setPosting} />
      </>}
      {purchasesOpened && <div hidden={view !== 'purchases'}>
        <div className="workspace-title"><h1>ক্রয় ও পণ্য গ্রহণ</h1></div>
        <ShopPurchases token={token} scope={userId + ':' + shop.id} onExpired={onExpired} onBusy={setPosting} />
      </div>}
      {view === 'sales' && <>
        <div className="workspace-title"><h1>বিক্রি</h1></div>
        <ShopSales token={token} scope={userId + ':' + shop.id} onExpired={onExpired} onBusy={setPosting} />
      </>}
      {view === 'inventory' && <>
        <div className="workspace-title"><h1>মজুত</h1></div>
        <ShopInventory token={token} scope={userId + ':' + shop.id} onBusy={setPosting} onExpired={onExpired} />
      </>}
      <div hidden={view !== 'ledger'}>
        <div className="workspace-title">
          <h1>গ্রাহকের খাতা</h1>
          <button className="primary workspace-add" disabled={creating || logoutPending || posting} onClick={() => {
            setCreating(true)
            setNotice('')
            setError('')
            setBusinessDate(todayInDhaka())
          }}>গ্রাহক যোগ করুন</button>
        </div>
        {notice && <p className="notice" role="status">{notice}</p>}
        <div className="workspace-grid">
          <section className="ledger-panel workspace-list" aria-labelledby="customer-list-title">
            <h2 id="customer-list-title">গ্রাহক তালিকা</h2>
            <form key={query} role="search" className="customer-search" onSubmit={event => {
              event.preventDefault()
              setQuery(String(new FormData(event.currentTarget).get('query') ?? '').trim())
            }}>
              <input ref={searchInput} name="query" type="search" aria-label="গ্রাহকের নাম দিয়ে খুঁজুন"
                placeholder="নাম দিয়ে খুঁজুন" defaultValue={query} maxLength={100} />
              <button className="secondary">খুঁজুন</button>
            </form>
            <div className="workspace-filters" role="group" aria-label="গ্রাহকের অবস্থা">
              <button type="button" aria-pressed={!archived} disabled={posting} onClick={() => changeArchiveFilter(false)}>সক্রিয়</button>
              <button type="button" aria-pressed={archived} disabled={posting} onClick={() => changeArchiveFilter(true)}>আর্কাইভ</button>
            </div>
            {query && <div className="search-context">
              <span>খোঁজ: {query}</span>
              <button className="secondary" type="button" onClick={() => {
                setQuery('')
                requestAnimationFrame(() => searchInput.current?.focus())
              }}>খোঁজ মুছুন</button>
            </div>}
            <CustomerList key={archived + ':' + query + ':' + revision} access={access}
              query={query} archived={archived} selected={selected} onSelect={id => { if (!pending && !posting) select(id) }} />
          </section>
          <div ref={detail} tabIndex={-1} role="group" className="workspace-detail"
            aria-label={creating ? 'নতুন গ্রাহক' : 'গ্রাহকের হিসাব'}>
            {(creating || selected) && <button className="secondary workspace-back" type="button"
              disabled={pending || posting} onClick={returnToList}>গ্রাহক তালিকায় ফিরুন</button>}
            {creating ? (
              <section className="ledger-panel" aria-labelledby="add-customer-title">
                <h2 id="add-customer-title">নতুন গ্রাহক</h2>
                {error && <p className="error" role="alert">{error}</p>}
                <form onSubmit={submit}>
                  <fieldset disabled={pending || logoutPending} className="customer-fields">
                    <div><label htmlFor="customer-name">গ্রাহকের নাম</label><input id="customer-name" name="name" required /></div>
                    <div><label htmlFor="customer-phone">ফোন নম্বর (ঐচ্ছিক)</label><input id="customer-phone" name="phone" type="tel" /></div>
                    <div>
                      <label htmlFor="customer-due">শুরুর বাকি (টাকা, ঐচ্ছিক)</label>
                      <input id="customer-due" name="due" inputMode="decimal" placeholder="০.০০" aria-describedby="opening-date" />
                      <p className="hint" id="opening-date">বাকি থাকলে ঢাকার তারিখ {normalizeDateDigits(businessDate)}-এ যোগ হবে।</p>
                    </div>
                    <div className="ledger-controls">
                      <button className="primary">{pending ? 'যোগ হচ্ছে…' : 'গ্রাহক সংরক্ষণ করুন'}</button>
                      <button className="secondary" type="button" onClick={() => {
                        if (selected) setCreating(false)
                        else returnToList()
                      }}>ফিরে যান</button>
                    </div>
                  </fieldset>
                </form>
              </section>
            ) : selected ? (
              <CustomerHistory key={selected + ':' + revision} access={access} id={selected}
                scope={userId + ':' + shop.id} disabled={logoutPending} onPosting={setPosting} onPosted={posted}
                onCorrected={corrected} onRefresh={() => setRevision(value => value + 1)} />
            ) : (
              <section className="ledger-panel ledger-empty"><p>হিসাব দেখতে তালিকা থেকে একজন গ্রাহক বাছুন।</p></section>
            )}
          </div>
        </div>
      </div>
    </main>
  )
}
