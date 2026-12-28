import type { HealthResponse } from '../types/health'
import type {
  JobCreateRequest,
  JobSummaryResponse,
  LoginStatusResponse,
} from '../types/job'
import type { WorkbookUploadResponse } from '../types/workbook'

export async function fetchHealth(): Promise<HealthResponse> {
  const response = await fetch('/api/health')
  if (!response.ok) {
    throw new Error(`Health check failed (${response.status})`)
  }
  return response.json() as Promise<HealthResponse>
}

export async function uploadWorkbook(file: File): Promise<WorkbookUploadResponse> {
  const formData = new FormData()
  formData.append('file', file)

  const response = await fetch('/api/workbooks/upload', {
    method: 'POST',
    body: formData,
  })

  if (!response.ok) {
    let message = `Upload failed (${response.status})`
    try {
      const err = (await response.json()) as { detail?: string }
      if (err.detail) message = err.detail
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(message)
  }

  return response.json() as Promise<WorkbookUploadResponse>
}

export async function createJob(
  payload: JobCreateRequest,
): Promise<JobSummaryResponse> {
  const response = await fetch('/api/jobs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

  if (!response.ok) {
    let message = `Failed to create job (${response.status})`
    try {
      const err = (await response.json()) as { detail?: string }
      if (err.detail) message = err.detail
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(message)
  }

  return response.json() as Promise<JobSummaryResponse>
}

export async function startManualLogin(
  jobId: string,
  trackingUrl: string,
): Promise<LoginStatusResponse> {
  const response = await fetch(`/api/jobs/${jobId}/login/start`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ tracking_url: trackingUrl }),
  })

  if (!response.ok) {
    let message = `Failed to open login browser (${response.status})`
    try {
      const err = (await response.json()) as { detail?: string }
      if (err.detail) message = err.detail
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(message)
  }

  return response.json() as Promise<LoginStatusResponse>
}

export async function confirmManualLogin(
  jobId: string,
): Promise<LoginStatusResponse> {
  const response = await fetch(`/api/jobs/${jobId}/login/confirm`, {
    method: 'POST',
  })

  if (!response.ok) {
    let message = `Failed to confirm login (${response.status})`
    try {
      const err = (await response.json()) as { detail?: string }
      if (err.detail) message = err.detail
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(message)
  }

  return response.json() as Promise<LoginStatusResponse>
}
