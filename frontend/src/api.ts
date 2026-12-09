export type Kind = 'DEPOSIT' | 'TRANSFER' | 'WITHDRAW' | 'REVERSAL'
export type Status = 'PENDING' | 'SUCCEEDED' | 'FAILED' | 'REVERSED'
export type Wallet = {id: string; balance: number; suspended: boolean; currency: 'XAF'; minimum: number; maximum: number}
export type Movement = {
  id: string; reference: string; kind: Kind; status: Status; amount: number; fee: number; currency: 'XAF'
  counterparty: string; note: string; failure: string; created_at: string; completed_at: string | null
  reversed_at: string | null; current_balance?: number; before: number | null; after: number | null; estimate?: number; original_id: string | null; reversal_id: string | null
}
export type Person = {
  id: number; first_name: string; last_name: string; phone: string | null; email: string
  permissions: string[]; pin_set: boolean
}
export type Summary = {
  wallet: Wallet; incoming: number; outgoing: number
  recent: Movement[]; series: { date: string; incoming: number; outgoing: number }[]
}
export type Page<T> = {count: number; next: string | null; previous: string | null; results: T[]}
export type Beneficiary = {id?: string; name: string; masked_id: string; selection: string}

type Problem = {code?: string; message?: string; fields?: Record<string, string[]>; retry_after?: number}
export class ApiError extends Error {
  constructor(public status: number, public problem: Problem = {}) {
    super(problem.message || 'Le service ne répond pas. Réessayez dans un instant.')
  }
  get unknownOutcome() { return this.status === 0 || this.status >= 500 }
}

export const apiPath = (path: string) => '/api/v1' + path
const csrfCookie = () => document.cookie.split('; ').find(part => part.startsWith('csrftoken='))?.slice(10)

export async function api<T>(path: string, options: {method?: string; body?: unknown; key?: string} = {}): Promise<T> {
  const method = options.method || 'GET'
  const headers = new Headers({Accept: 'application/json'})
  if (method !== 'GET') {
    if (!csrfCookie()) await api('/auth/csrf/')
    headers.set('X-CSRFToken', csrfCookie() || '')
  }
  if (options.body !== undefined) headers.set('Content-Type', 'application/json')
  if (options.key) headers.set('Idempotency-Key', options.key)
  let response: Response
  try {
    response = await fetch(apiPath(path), {method, headers, credentials: 'same-origin',
      body: options.body === undefined ? undefined : JSON.stringify(options.body), signal: AbortSignal.timeout(9000)})
  } catch {
    throw new ApiError(0)
  }
  if (response.status === 204) return undefined as T
  const payload = await response.json().catch(() => null)
  if (!response.ok || !payload) throw new ApiError(response.status, payload || {})
  return payload as T
}

export function operationKey(id: string) {
  const name = 'ledgerpay:confirmation:' + id
  const saved = sessionStorage.getItem(name)
  if (saved) return saved
  const key = crypto.randomUUID()
  sessionStorage.setItem(name, key)
  return key
}
