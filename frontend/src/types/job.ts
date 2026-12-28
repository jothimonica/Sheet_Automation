export type TrackingFieldKey = 'status' | 'delivery_date' | 'location' | 'remarks'

export const TRACKING_FIELDS: Array<{
  key: TrackingFieldKey
  label: string
}> = [
  { key: 'status', label: 'Delivery Status' },
  { key: 'delivery_date', label: 'Delivery / Event Date' },
  { key: 'location', label: 'Current Location' },
  { key: 'remarks', label: 'Remarks / Details' },
]

export type JobState =
  | 'CREATED'
  | 'READY'
  | 'AWAITING_LOGIN'
  | 'AUTHENTICATED'
  | 'RUNNING'
  | 'PAUSED_AUTH'
  | 'COMPLETED'
  | 'CANCELLED'
  | 'FAILED'

export interface ColumnMapping {
  sheet_name: string
  consignment_column: number
  destination_columns: Partial<Record<TrackingFieldKey, number>>
}

export interface JobCreateRequest {
  workbook_id: string
  mapping: ColumnMapping
}

export interface JobSummaryResponse {
  job_id: string
  workbook_id: string
  state: JobState
  mapping: ColumnMapping
  total_consignments: number
  blank_rows: number
  duplicate_count: number
  tracking_url?: string | null
}

export interface LoginStatusResponse {
  job_id: string
  state: JobState
  tracking_url: string
  current_url: string | null
  message: string
}
