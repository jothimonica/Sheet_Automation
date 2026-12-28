import type {
  AdapterType,
  BrowserInspectResult,
  FillMode,
  HealthInfo,
  JobStatusResponse,
  PortalMode,
  SpreadsheetSummary,
  UniversalConfig,
} from './types'

async function parseError(res: Response): Promise<string> {
  try {
    const data = await res.json()
    if (typeof data?.detail === 'string') return data.detail
  } catch {
    // ignore JSON parse failure
  }
  return `Request failed (${res.status})`
}

async function apiJson<T>(
  path: string,
  options: RequestInit = {},
  token?: string,
): Promise<T> {
  const headers = new Headers(options.headers)
  if (token) headers.set('X-Session-Token', token)
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const res = await fetch(path, { ...options, headers })
  if (!res.ok) {
    throw new Error(await parseError(res))
  }
  return (await res.json()) as T
}

export const api = {
  health: () => apiJson<HealthInfo>('/api/health'),

  createSession: () =>
    apiJson<{ session_id: string; zero_retention: boolean; ttl_seconds: number }>(
      '/api/session',
      { method: 'POST' },
    ),

  connectWebsite: (
    token: string,
    payload: { portal_mode: PortalMode; target_url: string; adapter_type: AdapterType },
  ) =>
    apiJson<{ target_url: string; portal_mode: PortalMode; adapter_type: AdapterType }>(
      '/api/session/connect',
      { method: 'POST', body: JSON.stringify(payload) },
      token,
    ),

  openBrowser: (token: string) =>
    apiJson<{ opened: boolean; url: string; title: string }>(
      '/api/session/browser/open',
      { method: 'POST' },
      token,
    ),

  inspectBrowser: (token: string) =>
    apiJson<BrowserInspectResult>('/api/session/browser/inspect', { method: 'POST' }, token),

  uploadSpreadsheet: (token: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return apiJson<SpreadsheetSummary>(
      '/api/session/upload',
      { method: 'POST', body: form },
      token,
    )
  },

  loadSample: (token: string) =>
    apiJson<SpreadsheetSummary>('/api/session/sample', { method: 'POST' }, token),

  selectSheet: (token: string, sheet_name: string) =>
    apiJson<SpreadsheetSummary>(
      '/api/session/sheet',
      { method: 'POST', body: JSON.stringify({ sheet_name }) },
      token,
    ),

  configure: (
    token: string,
    payload: {
      lookup_column: string
      selected_columns: string[]
      field_mapping: Record<string, string>
      fill_mode: FillMode
      universal_config: UniversalConfig
    },
  ) =>
    apiJson<{
      total_records: number
      cells_to_fill: number
      lookup_column: string
      selected_columns: string[]
    }>('/api/session/configure', { method: 'POST', body: JSON.stringify(payload) }, token),

  runJob: (token: string) =>
    apiJson<{ started: boolean; job_status: string }>(
      '/api/session/run',
      { method: 'POST' },
      token,
    ),

  getStatus: (token: string) => apiJson<JobStatusResponse>('/api/session/status', {}, token),

  resumeJob: (token: string) =>
    apiJson<{ resumed: boolean }>('/api/session/resume', { method: 'POST' }, token),

  cancelJob: (token: string) =>
    apiJson<{ cancelled: boolean }>('/api/session/cancel', { method: 'POST' }, token),

  downloadUpdatedFile: async (
    token: string,
    wipeAfter: boolean,
  ): Promise<{ blob: Blob; filename: string }> => {
    const res = await fetch('/api/session/download', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Session-Token': token,
      },
      body: JSON.stringify({ wipe_after: wipeAfter }),
    })
    if (!res.ok) {
      throw new Error(await parseError(res))
    }
    const filename = res.headers.get('X-Output-Filename') || 'Automated_Sheet.xlsx'
    const blob = await res.blob()
    return { blob, filename }
  },

  wipeSession: (token: string) =>
    apiJson<{ wiped: boolean }>('/api/session', { method: 'DELETE' }, token),
}
