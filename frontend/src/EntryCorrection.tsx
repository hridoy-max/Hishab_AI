import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError } from './auth'
import { commitCorrection, previewCorrection, readCorrectionDraft, readEntry } from './corrections'
import type { Allocation, Change, EntryDetail, EntryState, Plan } from './corrections'
import { formatPaisa, parsePaisa } from './customers'
import type { Entry } from './customers'

const timestamps = new Intl.DateTimeFormat('bn-BD', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Dhaka', hourCycle: 'h23',
})

function stateAmount(state: EntryState) {
  return state.voided ? 'বাতিল' : formatPaisa(state.amount_paisa)
}

function Allocations({ items, name }: { items: Allocation[]; name: (id: string) => string }) {
  if (!items.length) return <p className="hint">কোনো বরাদ্দ নেই।</p>
  return <ul className="correction-items">{items.map(item => (
    <li key={item.obligation_id}><span>{name(item.obligation_id)}</span><strong>{formatPaisa(item.amount_paisa)}</strong></li>
  ))}</ul>
}

function EditRow({ entry, name, onRemove }: { entry: Entry; name: string; onRemove?: () => void }) {
  const [voided, setVoided] = useState(false)
  const id = entry.id
  return (
    <div className="correction-row">
      <strong>{name}</strong>
      <label htmlFor={'action-' + id}>পরিবর্তন</label>
      <select id={'action-' + id} name={'action-' + id} value={voided ? 'void' : 'amend'}
        onChange={event => setVoided(event.target.value === 'void')}>
        <option value="amend">অঙ্ক সংশোধন</option>
        {entry.kind !== 'opening' && <option value="void">লেনদেন বাতিল</option>}
      </select>
      {!voided && <>
        <label htmlFor={'amount-' + id}>নতুন অঙ্ক (টাকা)</label>
        <input id={'amount-' + id} name={'amount-' + id} inputMode="decimal" required />
      </>}
      {onRemove && <button type="button" className="secondary" onClick={onRemove}>এই লেনদেন সরান</button>}
    </div>
  )
}

export default function EntryCorrection({
  token, id, entries, archived, storageKey, describe, disabled, onBusy, onExpired, onComplete, onRefresh, onClose,
}: {
  token: string
  id: string
  entries: Entry[]
  archived: boolean
  storageKey: string
  describe: (entry: Entry) => string
  disabled: boolean
  onBusy: (busy: boolean) => void
  onExpired: () => void
  onComplete: () => void
  onRefresh: () => void
  onClose: () => void
}) {
  const [detail, setDetail] = useState<EntryDetail>()
  const [reading, setReading] = useState(true)
  const [editing, setEditing] = useState(false)
  const [extras, setExtras] = useState<string[]>([])
  const [choice, setChoice] = useState('')
  const [preview, setPreview] = useState<{ plan: Plan; versions: Record<string, number>; key: string }>()
  const [committing, setCommitting] = useState(() => readCorrectionDraft(storageKey))
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [blocking, setBlocking] = useState<string[]>([])
  const [stale, setStale] = useState(false)
  const guard = useRef(false)
  const panel = useRef<HTMLElement>(null)
  const previewTitle = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    panel.current?.focus()
    const controller = new AbortController()
    void readEntry(token, id, controller.signal).then(result => {
      if (!controller.signal.aborted) setDetail(result)
    }).catch(failure => {
      if (controller.signal.aborted) return
      if (failure instanceof ApiError && failure.status === 401) onExpired()
      else setError(failure instanceof Error ? failure.message : 'লেনদেন লোড হয়নি।')
    }).finally(() => {
      if (!controller.signal.aborted) setReading(false)
    })
    return () => controller.abort()
  }, [token, id, onExpired])

  function name(entryId: string) {
    const entry = detail?.entry.id === entryId ? detail.entry : entries.find(item => item.id === entryId)
    return entry ? describe(entry) : entryId
  }

  const selected = detail ? [detail.entry, ...entries.filter(entry => extras.includes(entry.id))] : []
  const available = entries.filter(entry => entry.id !== id && !entry.voided && !extras.includes(entry.id))
  const cannotEdit = archived || !detail || detail.entry.voided || detail.source === 'sale'

  async function run(operation: () => Promise<void>) {
    if (disabled || guard.current) return
    guard.current = true
    setPending(true)
    onBusy(true)
    setError('')
    setBlocking([])
    try {
      await operation()
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onExpired()
      else {
        setError(failure instanceof Error ? failure.message : 'অনুরোধটি সম্পন্ন হয়নি।')
        if (failure instanceof ApiError) setBlocking(failure.entryIds)
      }
    } finally {
      guard.current = false
      setPending(false)
      onBusy(false)
    }
  }

  function prepare(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (cannotEdit || committing || preview) return
    const values = new FormData(event.currentTarget)
    const reason = String(values.get('reason') ?? '').trim()
    if (Array.from(reason).length < 3 || Array.from(reason).length > 200) {
      setError('সংশোধনের কারণ ৩ থেকে ২০০ অক্ষরের মধ্যে লিখুন।')
      return
    }
    const actions: Change[] = []
    const versions: Record<string, number> = {}
    for (const entry of selected) {
      versions[entry.id] = entry.version
      if (values.get('action-' + entry.id) === 'void') {
        actions.push({ entry_id: entry.id, action: 'void' })
        continue
      }
      const raw = String(values.get('amount-' + entry.id) ?? '')
      const amount = parsePaisa(raw)
      if (!raw.trim() || amount === null || (amount === 0 && entry.kind !== 'opening')) {
        setError('সঠিক নতুন অঙ্ক দিন। শুধু শুরুর বাকি শূন্য করা যায়।')
        return
      }
      actions.push({ entry_id: entry.id, action: 'amend', amount_paisa: amount })
    }
    void run(async () => {
      const plan = await previewCorrection(token, actions, versions, reason, crypto.randomUUID())
      setPreview({ plan, versions, key: crypto.randomUUID() })
      requestAnimationFrame(() => previewTitle.current?.focus())
    })
  }

  function confirm() {
    const draft = committing ?? (preview && {
      entryId: id, planId: preview.plan.plan_id, hash: preview.plan.hash, versions: preview.versions, key: preview.key,
    })
    if (!draft) return
    void run(async () => {
      sessionStorage.setItem(storageKey, JSON.stringify(draft))
      setCommitting(draft)
      try {
        await commitCorrection(token, draft)
        sessionStorage.removeItem(storageKey)
        onComplete()
      } catch (failure) {
        if (failure instanceof ApiError && ['PLAN_STALE', 'PLAN_MISMATCH', 'PLAN_COMMITTED', 'NOT_FOUND'].includes(failure.code ?? '')) {
          sessionStorage.removeItem(storageKey)
          setCommitting(undefined)
          setPreview(undefined)
          setStale(true)
        }
        throw failure
      }
    })
  }

  return (
    <section className="entry-detail" ref={panel} tabIndex={-1} aria-labelledby="entry-detail-title" aria-busy={reading || pending}>
      <div className="entry-detail-heading">
        <h3 id="entry-detail-title">লেনদেনের বিস্তারিত</h3>
        <button type="button" className="secondary" disabled={pending} onClick={onClose}>বিস্তারিত বন্ধ করুন</button>
      </div>
      {error && <p className="error" role="alert">{error}{blocking.length > 0 && ' · ' + blocking.map(name).join(' · ')}</p>}
      {reading && <p role="status">লেনদেন লোড হচ্ছে…</p>}
      {detail && (
        <>
          <p className="entry-reference">{describe(detail.entry)}</p>
          <dl className="entry-totals">
            <div><dt>মূল অঙ্ক</dt><dd>{formatPaisa(detail.entry.original_amount_paisa)}</dd></div>
            <div><dt>বর্তমান অঙ্ক</dt><dd>{stateAmount(detail.entry)}</dd></div>
            <div><dt>উৎস</dt><dd>{detail.source === 'sale' ? 'পণ্যভিত্তিক বিক্রি' : detail.source === 'writeoff' ? 'বাকি মওকুফ' : 'সরাসরি এন্ট্রি'}</dd></div>
          </dl>
          {detail.entry.note && <p className="entry-reference">{detail.entry.note}</p>}
          {(detail.allocations.length > 0 || detail.original_allocations.length > 0) && (
            <details className="entry-audit">
              <summary>আদায়ের বরাদ্দ</summary>
              <p>মূল বরাদ্দ</p><Allocations items={detail.original_allocations} name={name} />
              <p>বর্তমান বরাদ্দ</p><Allocations items={detail.allocations} name={name} />
            </details>
          )}
          {detail.revisions.length > 0 && (
            <details className="entry-audit">
              <summary>সংশোধনের ইতিহাস</summary>
              <ul className="correction-items">{detail.revisions.map(revision => (
                <li key={revision.group_id}>
                  <span>{revision.reason}<small>{timestamps.format(new Date(revision.posted_at))}</small></span>
                  <strong>{stateAmount(revision.before)} → {stateAmount(revision.after)}</strong>
                </li>
              ))}</ul>
            </details>
          )}
          {detail.source === 'sale' && <p className="hint">এই এন্ট্রি সংশোধন করতে মূল পণ্যভিত্তিক বিক্রি ব্যবহার করুন।</p>}
          {archived && <p className="hint">সংশোধনের আগে গ্রাহককে আর্কাইভ থেকে ফিরিয়ে আনতে হবে।</p>}
          {!cannotEdit && !editing && !committing && (
            <button type="button" className="primary" disabled={disabled} onClick={() => setEditing(true)}>সংশোধন শুরু করুন</button>
          )}
        </>
      )}
      {editing && !cannotEdit && (
        <form onSubmit={prepare} hidden={Boolean(preview || committing || stale)}>
          <fieldset className="customer-fields" disabled={disabled || pending}>
            {selected.map(entry => <EditRow key={entry.id} entry={entry} name={name(entry.id)}
              onRemove={entry.id === id ? undefined : () => setExtras(current => current.filter(value => value !== entry.id))} />)}
            {available.length > 0 && selected.length < 50 && (
              <div className="correction-row">
                <label htmlFor="related-entry">একসঙ্গে সংশোধনের জন্য অন্য লেনদেন</label>
                <select id="related-entry" value={choice} onChange={event => setChoice(event.target.value)}>
                  <option value="">লেনদেন বাছুন</option>
                  {available.map(entry => <option key={entry.id} value={entry.id}>{describe(entry)}</option>)}
                </select>
                <button type="button" className="secondary" disabled={!choice} onClick={() => {
                  setExtras(current => [...current, choice])
                  setChoice('')
                }}>পরিকল্পনায় যোগ করুন</button>
              </div>
            )}
            <div><label htmlFor="correction-reason">সংশোধনের কারণ</label><input id="correction-reason" name="reason" required /></div>
            <div className="posting-actions">
              <button className="primary">{pending ? 'প্রিভিউ হচ্ছে…' : 'প্রভাব দেখুন'}</button>
              <button type="button" className="secondary" onClick={() => {
                setEditing(false)
                setExtras([])
                setChoice('')
                setError('')
                setBlocking([])
              }}>ফিরে যান</button>
            </div>
          </fieldset>
        </form>
      )}
      {preview && (
        <div className="correction-preview" aria-label="সংশোধনের প্রিভিউ">
          <h4 ref={previewTitle} tabIndex={-1}>সংশোধন করলে যা বদলাবে</h4>
          <ul className="correction-items">
            {preview.plan.impact.entries.map(change => (
              <li key={change.entry_id}><span>{name(change.entry_id)}</span><strong>{stateAmount(change.before)} → {stateAmount(change.after)}</strong></li>
            ))}
            {preview.plan.impact.balances.map(change => (
              <li key={change.customer_id}><span>গ্রাহকের বাকি</span><strong>{formatPaisa(change.before_paisa)} → {formatPaisa(change.after_paisa)}</strong></li>
            ))}
          </ul>
          {preview.plan.impact.allocations.map(change => (
            <div key={change.source_id} className="correction-row">
              <strong>{name(change.source_id)}</strong>
              <span>আগের বরাদ্দ</span><Allocations items={change.before} name={name} />
              <span>সংশোধিত বরাদ্দ</span><Allocations items={change.after} name={name} />
            </div>
          ))}
        </div>
      )}
      {committing && !pending && <p className="notice" role="status">আগের অনুমোদনের ফল জানতে একই পরিকল্পনা আবার পাঠান।</p>}
      {(preview || committing) && <div className="posting-actions">
        <button type="button" className="primary" disabled={pending || disabled} onClick={confirm}>
          {pending ? 'পাঠানো হচ্ছে…' : committing ? 'আগের অনুমোদন আবার পাঠান' : 'সংশোধন নিশ্চিত করুন'}
        </button>
        {!committing && <button type="button" className="secondary" disabled={pending} onClick={() => setPreview(undefined)}>পরিবর্তন সম্পাদনা করুন</button>}
      </div>}
      {(stale || (!reading && !detail && !committing)) && (
        <button type="button" className="secondary" disabled={pending} onClick={onRefresh}>সর্বশেষ হিসাব লোড করুন</button>
      )}
    </section>
  )
}
