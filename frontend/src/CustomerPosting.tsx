import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError } from './auth'
import { parsePaisa, postCustomerEntry, todayInDhaka } from './customers'
import type { Customer, CustomerEntry, PostingKind } from './customers'

const labels = { credit_sale: 'বাকিতে বিক্রি', collection: 'বাকি আদায়' }
const rejected = new Set([
  'AMOUNT_EXCEEDS_DUE', 'BALANCE_LIMIT', 'BUSINESS_DATE_CHANGED', 'CUSTOMER_ARCHIVED',
  'INVALID_INPUT', 'ITEMIZED_SALES_REQUIRED', 'NOT_FOUND',
])

interface Draft {
  key: string
  fingerprint: string
  date: string
  kind: PostingKind
}

function readDraft(scope: string): Draft | undefined {
  try {
    const value = JSON.parse(sessionStorage.getItem(scope) ?? 'null')
    if (typeof value?.key === 'string' && typeof value.fingerprint === 'string'
      && typeof value.date === 'string' && (value.kind === 'credit_sale' || value.kind === 'collection')) {
      return value
    }
  } catch {
    // Storage access is checked before sending any write.
  }
}

async function fingerprint(entry: CustomerEntry) {
  const bytes = new TextEncoder().encode(JSON.stringify(entry))
  const digest = await crypto.subtle.digest('SHA-256', bytes)
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('')
}

export default function CustomerPosting({ token, scope, customer, disabled, onBusy, onPosted, onExpired }: {
  token: string
  scope: string
  customer: Customer
  disabled: boolean
  onBusy: (busy: boolean) => void
  onPosted: (kind: PostingKind) => void
  onExpired: () => void
}) {
  const storageKey = 'hishabai:posting:' + scope + ':' + customer.id
  const [draft, setDraft] = useState(() => readDraft(storageKey))
  const [kind, setKind] = useState<PostingKind | undefined>(draft?.kind)
  const [date, setDate] = useState(() => draft?.date ?? todayInDhaka())
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const [itemizedOnly, setItemizedOnly] = useState(false)
  const [archived, setArchived] = useState(customer.archived)
  const busy = useRef(false)
  const amountInput = useRef<HTMLInputElement>(null)
  const action = useRef<HTMLDivElement>(null)

  function open(next: PostingKind) {
    setKind(next)
    setDate(draft?.date ?? todayInDhaka())
    setError('')
    requestAnimationFrame(() => amountInput.current?.focus())
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!kind || disabled || busy.current) return
    const form = new FormData(event.currentTarget)
    const amount = parsePaisa(String(form.get('amount') ?? ''))
    const note = String(form.get('note') ?? '').trim()
    if (amount === null || amount <= 0) {
      setError('০.০১ থেকে ১০,০০,০০০ টাকা দিন। দশমিকের পর সর্বোচ্চ দুই অঙ্ক দিন।')
      return
    }
    if (Array.from(note).length > 200) {
      setError('নোট সর্বোচ্চ ২০০ অক্ষরের হতে পারবে।')
      return
    }

    const entry: CustomerEntry = {
      kind, customer_id: customer.id, amount_paisa: amount, expected_business_date: date, note: note || null,
    }
    busy.current = true
    setPending(true)
    onBusy(true)
    setError('')
    let attempted = false
    try {
      const hash = await fingerprint(entry)
      if (draft && draft.fingerprint !== hash) {
        setError('আগের অনুরোধের ফল জানা যায়নি। আগের টাকার পরিমাণ ও নোট দিয়েই আবার চেষ্টা করুন।')
        return
      }
      const current = draft ?? { key: crypto.randomUUID(), fingerprint: hash, date, kind }
      sessionStorage.setItem(storageKey, JSON.stringify(current))
      setDraft(current)
      attempted = true
      await postCustomerEntry(token, entry, current.key)
      sessionStorage.removeItem(storageKey)
      onPosted(kind)
    } catch (failure) {
      if (!attempted) {
        setError('এই ট্যাবে পুনরায় পাঠানোর তথ্য রাখা যায়নি। লেনদেন পাঠানো হয়নি।')
        return
      }
      if (failure instanceof ApiError) {
        if (failure.status === 401) {
          onExpired()
          return
        }
        if (failure.code && rejected.has(failure.code)) {
          sessionStorage.removeItem(storageKey)
          setDraft(undefined)
          if (failure.code === 'BUSINESS_DATE_CHANGED') setDate(todayInDhaka())
          if (failure.code === 'ITEMIZED_SALES_REQUIRED') setItemizedOnly(true)
          if (failure.code === 'CUSTOMER_ARCHIVED') setArchived(true)
        }
        setError(failure.message)
      } else {
        setError('লেনদেন সংরক্ষণ হয়েছে কি না জানা যায়নি। একই পরিমাণ ও নোট দিয়ে আবার চেষ্টা করুন।')
      }
    } finally {
      busy.current = false
      setPending(false)
      onBusy(false)
    }
  }

  if (!draft && (archived || customer.archived)) {
    return <p className="hint posting-hint">গ্রাহকটি আর্কাইভে আছে। এই খাতায় নতুন লেনদেন যোগ করা যাবে না।</p>
  }

  return (
    <div className="posting-panel">
      {!kind ? (
        <div ref={action} className="posting-actions">
          <button type="button" className="primary" disabled={disabled || itemizedOnly || draft?.kind === 'collection'}
            onClick={() => open('credit_sale')}>{labels.credit_sale}</button>
          <button type="button" className="secondary" disabled={disabled || draft?.kind === 'credit_sale'}
            onClick={() => open('collection')}>{labels.collection}</button>
        </div>
      ) : (
        <form aria-labelledby="posting-title" onSubmit={submit}>
          <h3 id="posting-title">{labels[kind]}</h3>
          {draft && !pending && <p className="notice" role="status">আগের অনুরোধটি যাচাই করতে একই পরিমাণ ও নোট দিয়ে আবার পাঠান।</p>}
          {error && <p className="error" role="alert">{error}</p>}
          <fieldset className="customer-fields" disabled={pending || disabled}>
            <div>
              <label htmlFor="posting-amount">পরিমাণ (টাকা)</label>
              <input ref={amountInput} id="posting-amount" name="amount" inputMode="decimal" placeholder="০.০০" required />
            </div>
            <div>
              <label htmlFor="posting-note">নোট (ঐচ্ছিক)</label>
              <input id="posting-note" name="note" />
            </div>
            <p className="hint">হিসাবের তারিখ <time dateTime={date}>{date.replace(/\d/g, digit => '০১২৩৪৫৬৭৮৯'[Number(digit)])}</time> (ঢাকা)</p>
            <div className="posting-actions">
              <button className="primary" disabled={(itemizedOnly && kind === 'credit_sale') || archived}>
                {pending ? 'পাঠানো হচ্ছে…' : draft ? 'আবার পাঠান' : 'লেনদেন সংরক্ষণ করুন'}
              </button>
              <button type="button" className="secondary" onClick={() => {
                setKind(undefined)
                setError('')
                requestAnimationFrame(() => action.current?.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus())
              }}>বন্ধ করুন</button>
            </div>
          </fieldset>
        </form>
      )}
      {itemizedOnly && <p className="hint posting-hint">এই দোকানে পণ্যভিত্তিক বিক্রি চালু আছে। বাকিতে বিক্রি লিখতে পণ্যভিত্তিক বিক্রির পর্দা প্রয়োজন।</p>}
    </div>
  )
}
