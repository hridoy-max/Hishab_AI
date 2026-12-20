import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError, createShop, signOut, submitAuth } from './auth'
import type { Session } from './auth'
import CustomerWorkspace from './CustomerWorkspace'

type View = 'login' | 'signup' | 'resend-verification'

const views = {
  login: { title: 'আপনার অ্যাকাউন্ট', description: 'লগইন করতে আপনার ইমেইল ও পাসওয়ার্ড দিন।', button: 'লগইন করুন' },
  signup: { title: 'অ্যাকাউন্ট তৈরি করুন', description: 'শুরু করতে আপনার ইমেইল ও একটি পাসওয়ার্ড দিন।', button: 'অ্যাকাউন্ট তৈরি করুন' },
  'resend-verification': { title: 'যাচাইয়ের লিংক পাঠান', description: 'অ্যাকাউন্ট তৈরির সময় যে ইমেইল দিয়েছিলেন, সেটি লিখুন।', button: 'লিংক পাঠান' },
}

export default function App() {
  const [view, setView] = useState<View>('login')
  const [email, setEmail] = useState('')
  const [passwordVisible, setPasswordVisible] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [session, setSession] = useState<Session>()
  const shopKeys = useRef(new Map<string, string>())
  const shop = session?.identity.shop
  const expiresAt = session?.expiresAt
  const screen = views[view]

  const expireSession = useCallback(() => {
    shopKeys.current.clear()
    setSession(undefined)
    setError('')
    setNotice('সেশনের মেয়াদ শেষ হয়েছে। আবার লগইন করুন।')
  }, [])

  useEffect(() => {
    if (expiresAt === undefined) return
    const timeout = window.setTimeout(expireSession, Math.max(0, expiresAt - Date.now()))
    return () => window.clearTimeout(timeout)
  }, [expireSession, expiresAt])

  function switchView(next: View) {
    setView(next)
    setError('')
    setNotice('')
    setPasswordVisible(false)
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return
    const form = event.currentTarget
    const password = String(new FormData(form).get('password') ?? '')
    setError('')
    setNotice('')
    const passwordLength = Array.from(password).length
    if (view === 'signup' && (passwordLength < 6 || passwordLength > 8)) {
      setError('পাসওয়ার্ড ৬ থেকে ৮ অক্ষরের হতে হবে।')
      return
    }
    setPending(true)
    try {
      const result = await submitAuth(view, email.trim(), password)
      form.reset()
      switchView('login')
      if (result) setSession(result)
      else setNotice('যাচাইয়ের নির্দেশনা পেতে ইনবক্স ও স্প্যাম ফোল্ডার দেখুন। লিংক দিয়ে ইমেইল যাচাই করে তারপর লগইন করুন।')
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'আবার চেষ্টা করুন।')
    } finally {
      setPending(false)
    }
  }

  async function logout() {
    if (!session || pending) return
    setPending(true)
    setError('')
    try {
      await signOut(session.token)
      shopKeys.current.clear()
      setSession(undefined)
      setNotice('আপনি লগআউট করেছেন।')
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) {
        shopKeys.current.clear()
        setSession(undefined)
        setNotice('আবার লগইন করুন।')
      } else {
        setError(failure instanceof Error ? failure.message : 'আবার চেষ্টা করুন।')
      }
    } finally {
      setPending(false)
    }
  }

  async function setupShop(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!session || shop || pending) return

    const rawName = String(new FormData(event.currentTarget).get('shopName') ?? '')
    const name = rawName.normalize('NFC').replace(/^\p{White_Space}+|\p{White_Space}+$/gu, '')
    setError('')
    setNotice('')
    if (!name || Array.from(name).length > 100 || /[\p{Cc}\p{Cs}]/u.test(rawName)) {
      setError('দোকানের নাম ১ থেকে ১০০ অক্ষরের মধ্যে লিখুন।')
      return
    }

    setPending(true)
    try {
      const key = shopKeys.current.get(name) ?? crypto.randomUUID()
      shopKeys.current.set(name, key)
      const created = await createShop(session.token, name, key)
      setSession(current => current?.token === session.token
        ? { ...current, identity: { ...current.identity, shop: created } }
        : current)
      shopKeys.current.clear()
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) {
        shopKeys.current.clear()
        setSession(undefined)
        setNotice('সেশন শেষ হয়েছে। আবার লগইন করুন।')
      } else {
        setError(failure instanceof Error ? failure.message : 'আবার চেষ্টা করুন।')
      }
    } finally {
      setPending(false)
    }
  }

  if (session && shop) {
    return <CustomerWorkspace key={shop.id} token={session.token} shop={shop} userId={session.identity.user_id}
      onExpired={expireSession} onLogout={() => void logout()} logoutPending={pending} logoutError={error} />
  }

  return (
    <main className="auth-layout">
      <header className="auth-header">
        <div className="brand" lang="en"><span className="brand-mark" lang="bn" aria-hidden="true">৳</span>HishabAI</div>
      </header>
      <aside className="brand-panel" aria-label="HishabAI">
        <div className="brand-copy">
          <strong>দোকানের সব হিসাব এক জায়গায়</strong>
          <p>বিক্রি, ক্রেতার বাকি আর পণ্যের মজুত দেখুন একসঙ্গে।</p>
        </div>
      </aside>
      <section className="auth-content" aria-labelledby="auth-title">
        <div className="auth-card">
          {!session && view !== 'resend-verification' && (
            <div className="view-switch" role="group" aria-label="অ্যাকাউন্ট অপশন">
              <button type="button" disabled={pending} aria-pressed={view === 'login'}
                onClick={() => switchView('login')}>লগইন</button>
              <button type="button" disabled={pending} aria-pressed={view === 'signup'}
                onClick={() => switchView('signup')}>সাইন আপ করুন</button>
            </div>
          )}
          <h1 id="auth-title">{session ? 'দোকান সেটআপ করুন' : screen.title}</h1>
          <p className="description">{session ? 'হিসাব রাখা শুরু করতে আপনার দোকানের নাম দিন।' : screen.description}</p>
          {notice && <p className="notice" role="status">{notice}</p>}
          {error && <p className="error" role="alert">{error}</p>}
          {session ? (
            <>
              <form onSubmit={setupShop}>
                <fieldset disabled={pending}>
                  <label htmlFor="shop-name">দোকানের নাম</label>
                  <input id="shop-name" name="shopName" required autoComplete="organization"
                    aria-describedby="shop-name-hint" placeholder="যেমন, মদিনা স্টোর" />
                  <p className="hint" id="shop-name-hint">সর্বোচ্চ ১০০ অক্ষর।</p>
                  <button className="primary" type="submit">{pending ? 'অপেক্ষা করুন…' : 'দোকান তৈরি করুন'}</button>
                </fieldset>
              </form>
              <div className="actions">
                <button type="button" disabled={pending} onClick={() => void logout()}>লগআউট করুন</button>
              </div>
            </>
          ) : (
            <>
              <form key={view} onSubmit={submit}>
                <fieldset disabled={pending}>
                  <label htmlFor="email">ইমেইল</label>
                  <input id="email" name="email" type="email" dir="ltr" value={email} required
                    maxLength={254} autoComplete="email" placeholder="name@example.com"
                    onChange={(event) => setEmail(event.target.value)} />
                  {view !== 'resend-verification' && (
                    <>
                      <label htmlFor="password">পাসওয়ার্ড</label>
                      <div className="password-field">
                        <input id="password" name="password" dir="ltr" required
                          type={passwordVisible ? 'text' : 'password'}
                          autoComplete={view === 'signup' ? 'new-password' : 'current-password'}
                          aria-describedby={view === 'signup' ? 'password-hint' : undefined} />
                        <button type="button" aria-controls="password" onClick={() => setPasswordVisible(!passwordVisible)}>
                          {passwordVisible ? 'লুকান' : 'দেখুন'}
                        </button>
                      </div>
                      {view === 'signup' && <p className="hint" id="password-hint">৬ থেকে ৮ অক্ষর দিন। অক্ষর, সংখ্যা ও চিহ্ন ব্যবহার করা যাবে।</p>}
                    </>
                  )}
                  <button className="primary" type="submit">{pending ? 'অপেক্ষা করুন…' : screen.button}</button>
                </fieldset>
              </form>
              <div className="actions">
                {view === 'login' ? (
                  <span>ইমেইল যাচাই হয়নি? <button type="button" disabled={pending} onClick={() => switchView('resend-verification')}>যাচাইয়ের লিংক আবার পাঠান</button></span>
                ) : (
                  <button type="button" disabled={pending} onClick={() => switchView('login')}>লগইনে ফিরুন</button>
                )}
              </div>
            </>
          )}
        </div>
      </section>
    </main>
  )
}
