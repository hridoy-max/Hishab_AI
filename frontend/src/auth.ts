type AuthAction = 'login' | 'signup' | 'resend-verification'

export interface Identity {
  user_id: string
  shop: Shop | null
}

interface Shop {
  id: string
  name: string
  currency: 'BDT'
  timezone: 'Asia/Dhaka'
}

interface LoginResponse {
  access_token: string
  expires_in: number
}

export interface Session {
  token: string
  expiresAt: number
  identity: Identity
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string | undefined
  readonly entryIds: string[]

  constructor(message: string, status: number, code?: string, entryIds: string[] = []) {
    super(message)
    this.status = status
    this.code = code
    this.entryIds = entryIds
  }
}

async function getIdentity(token: string): Promise<Identity> {
  const profile = await request('/me', { headers: { Authorization: 'Bearer ' + token } })
  return profile.json()
}

export async function request(path: string, init: RequestInit) {
  let response: Response
  try {
    response = await fetch('/api/v1' + path, { ...init, cache: 'no-store' })
  } catch {
    if (init.signal?.aborted) throw init.signal.reason
    throw new Error('সার্ভারের সঙ্গে সংযোগ করা যাচ্ছে না। আবার চেষ্টা করুন।')
  }

  if (!response.ok) {
    const body = await response.json().catch(() => undefined)
    const error = body?.error
    if (response.status === 401 && path === '/auth/login') {
      throw new Error('লগইন করা যায়নি। ইমেইল ও পাসওয়ার্ড মিলিয়ে দেখুন এবং ইমেইল যাচাই করা হয়েছে কি না নিশ্চিত করুন।')
    }
    const message = typeof error?.message_bn === 'string'
      ? error.message_bn
      : 'অনুরোধটি সম্পন্ন হয়নি। আবার চেষ্টা করুন।'
    const reference = typeof error?.request_id === 'string' ? ' (অনুরোধ আইডি ' + error.request_id + ')' : ''
    const entryIds = Array.isArray(error?.entry_ids)
      ? error.entry_ids.filter((id: unknown) => typeof id === 'string')
      : []
    throw new ApiError(message + reference, response.status, error?.code, entryIds)
  }
  return response
}

export async function submitAuth(action: AuthAction, email: string, password: string) {
  const response = await request('/auth/' + action, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(action === 'resend-verification' ? { email } : { email, password }),
  })

  if (action !== 'login') return

  const login: LoginResponse = await response.json()
  const expiresAt = Date.now() + login.expires_in * 1000
  try {
    const identity = await getIdentity(login.access_token)
    return { token: login.access_token, expiresAt, identity } satisfies Session
  } catch (error) {
    await signOut(login.access_token).catch(() => undefined)
    throw error
  }
}

export async function createShop(token: string, name: string, key: string): Promise<Shop> {
  try {
    const response = await request('/shops', {
      method: 'POST',
      headers: {
        Authorization: 'Bearer ' + token,
        'Content-Type': 'application/json',
        'Idempotency-Key': key,
      },
      body: JSON.stringify({ name }),
    })
    return await response.json()
  } catch (error) {
    if (error instanceof ApiError && error.code === 'SHOP_EXISTS') {
      const { shop } = await getIdentity(token)
      if (shop) return shop
    }
    throw error
  }
}

export async function signOut(token: string) {
  await request('/auth/logout', { method: 'POST', headers: { Authorization: 'Bearer ' + token } })
}
