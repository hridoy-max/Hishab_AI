import { request } from './auth'
import { parseAmounts } from './customers'
import type { Entry } from './customers'

export interface Allocation {
  obligation_id: string
  amount_paisa: bigint
}

export interface EntryState {
  amount_paisa: bigint
  version: number
  voided: boolean
}

export interface EntryDetail {
  entry: Entry & { original_amount_paisa: bigint }
  source: 'manual' | 'sale' | 'writeoff'
  source_id: string | null
  original_allocations: Allocation[]
  allocations: Allocation[]
  revisions: { group_id: string; reason: string; posted_at: string; before: EntryState; after: EntryState }[]
}

export type Change = { entry_id: string } & ({ action: 'amend'; amount_paisa: number } | { action: 'void' })

export interface Plan {
  plan_id: string
  hash: string
  impact: {
    entries: { entry_id: string; before: EntryState; after: EntryState }[]
    balances: { customer_id: string; before_paisa: bigint; after_paisa: bigint }[]
    allocations: { source_id: string; before: Allocation[]; after: Allocation[] }[]
  }
}

export interface ConfirmedCorrection {
  entryId: string
  planId: string
  hash: string
  versions: Record<string, number>
  key: string
}

export async function readEntry(token: string, id: string, signal: AbortSignal): Promise<EntryDetail> {
  const response = await request('/entries/' + encodeURIComponent(id), {
    signal,
    headers: { Authorization: 'Bearer ' + token },
  })
  return parseAmounts(await response.text())
}

export async function previewCorrection(
  token: string, actions: Change[], expectedVersions: Record<string, number>, reason: string, key: string,
): Promise<Plan> {
  const response = await write(token, '/correction-plans', key, {
    affected_ids: actions.map(action => action.entry_id),
    actions,
    expected_versions: expectedVersions,
    reason,
  })
  return parseAmounts(await response.text())
}

export async function commitCorrection(token: string, draft: ConfirmedCorrection) {
  await write(token, '/correction-plans/' + encodeURIComponent(draft.planId) + '/commit', draft.key, {
    expected_hash: draft.hash,
    expected_versions: draft.versions,
  })
}

function write(token: string, path: string, key: string, body: object) {
  return request(path, {
    method: 'POST',
    headers: {
      Authorization: 'Bearer ' + token,
      'Content-Type': 'application/json',
      'Idempotency-Key': key,
    },
    body: JSON.stringify(body),
  })
}

export function correctionStorageKey(scope: string, customerId: string) {
  return 'hishabai:correction:' + scope + ':' + customerId
}

export function readCorrectionDraft(storageKey: string): ConfirmedCorrection | undefined {
  try {
    const draft = JSON.parse(sessionStorage.getItem(storageKey) ?? 'null')
    if (typeof draft?.entryId === 'string' && typeof draft.planId === 'string'
      && typeof draft.hash === 'string' && typeof draft.key === 'string'
      && draft.versions && typeof draft.versions === 'object') return draft
  } catch {
    // Storage availability is checked before confirming a correction.
  }
}
