export type PortalMode = 'live' | 'mock'
export type AdapterType = 'auto' | 'dtdc' | 'mock_dtdc' | 'universal'
export type FillMode = 'empty_only' | 'overwrite'

export interface HealthInfo {
  status: string
  privileged: boolean
  zero_retention: boolean
  database: string
  active_sessions: number
}

export interface ColumnStat {
  name: string
  index: number
  non_empty: number
  empty: number
  samples: string[]
  suggested_field: string
}

export interface SpreadsheetSummary {
  filename: string
  size_bytes: number
  sheet_names: string[]
  selected_sheet: string
  headers: string[]
  total_rows: number
  column_stats: ColumnStat[]
  suggested_lookup: string
  suggested_mapping: Record<string, string>
  preview_rows: Array<Record<string, string | number>>
}

export interface UniversalConfig {
  search_selector: string
  submit_selector: string
  result_wait_ms: number
  custom_selectors: Record<string, string>
}

export interface JobRowResult {
  row_number: number
  record: string
  status: 'updated' | 'needs_review' | 'failed' | 'skipped'
  values: Record<string, string>
  message: string
}

export interface JobStatusResponse {
  job_status:
    | 'idle'
    | 'awaiting_user'
    | 'running'
    | 'paused_for_human'
    | 'completed'
    | 'failed'
    | 'cancelled'
  pause_reason: string
  processed_count: number
  total_count: number
  updated_count: number
  review_count: number
  failed_count: number
  current_record: string
  output_filename: string
  error_message: string
  results: JobRowResult[]
}

export interface BrowserInspectResult {
  open: boolean
  url?: string
  title?: string
  inputs: Array<{ id: string; name: string; placeholder: string; type: string; selector: string }>
  buttons: Array<{ id: string; text: string; selector: string }>
}
