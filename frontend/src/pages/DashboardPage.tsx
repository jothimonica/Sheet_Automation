import { useEffect, useRef, useState } from 'react'
import type { ChangeEvent } from 'react'
import { ColumnMappingPanel } from '../components/ColumnMappingPanel'
import { WorkbookPreview } from '../components/WorkbookPreview'
import {
  confirmManualLogin,
  createJob,
  fetchHealth,
  startManualLogin,
  uploadWorkbook,
} from '../services/api'
import type { HealthResponse } from '../types/health'
import type { ColumnMapping, JobSummaryResponse } from '../types/job'
import type { WorkbookUploadResponse } from '../types/workbook'

type ConnectionState = 'checking' | 'connected' | 'disconnected'

export function DashboardPage() {
  const [connection, setConnection] = useState<ConnectionState>('checking')
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [apiError, setApiError] = useState<string | null>(null)

  const [workbook, setWorkbook] = useState<WorkbookUploadResponse | null>(null)
  const [selectedSheet, setSelectedSheet] = useState<string>('')
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)

  const [job, setJob] = useState<JobSummaryResponse | null>(null)
  const [savingMapping, setSavingMapping] = useState(false)
  const [mappingError, setMappingError] = useState<string | null>(null)

  const [trackingUrl, setTrackingUrl] = useState<string>('')
  const [loginBusy, setLoginBusy] = useState(false)
  const [loginMessage, setLoginMessage] = useState<string | null>(null)
  const [loginError, setLoginError] = useState<string | null>(null)

  const fileInputRef = useRef<HTMLInputElement | null>(null)

  useEffect(() => {
    let active = true

    fetchHealth()
      .then((data) => {
        if (!active) return
        setHealth(data)
        setConnection('connected')
        setApiError(null)
      })
      .catch((err: unknown) => {
        if (!active) return
        setConnection('disconnected')
        setApiError(
          err instanceof Error ? err.message : 'Unable to reach backend',
        )
      })

    async function handleConfirmMapping(mapping: ColumnMapping) {
    if (!workbook) return
    setSavingMapping(true)
    setMappingError(null)

    try {
      const created = await createJob({
        workbook_id: workbook.workbook_id,
        mapping,
      })
      setJob(created)
      setLoginMessage(null)
      setLoginError(null)
    } catch (err: unknown) {
      setMappingError(
        err instanceof Error ? err.message : 'Failed to save column mapping.',
      )
    } finally {
      setSavingMapping(false)
    }
  }

  async function handleOpenLoginBrowser() {
    if (!job || !trackingUrl.trim()) return
    setLoginBusy(true)
    setLoginError(null)

    try {
      const res = await startManualLogin(job.job_id, trackingUrl.trim())
      setJob((prev) => (prev ? { ...prev, state: res.state, tracking_url: res.tracking_url } : prev))
      setLoginMessage(res.message)
    } catch (err: unknown) {
      setLoginError(
        err instanceof Error ? err.message : 'Failed to open login browser.',
      )
    } finally {
      setLoginBusy(false)
    }
  }

  async function handleConfirmLogin() {
    if (!job) return
    setLoginBusy(true)
    setLoginError(null)

    try {
      const res = await confirmManualLogin(job.job_id)
      setJob((prev) => (prev ? { ...prev, state: res.state } : prev))
      setLoginMessage(res.message)
    } catch (err: unknown) {
      setLoginError(
        err instanceof Error ? err.message : 'Failed to confirm login.',
      )
    } finally {
      setLoginBusy(false)
    }
  }

  return () => {
      active = false
    }
  }, [])

  async function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    if (!file) return

    setUploading(true)
    setUploadError(null)

    try {
      const result = await uploadWorkbook(file)
      setWorkbook(result)
      setSelectedSheet(result.sheets[0]?.name ?? '')
      setJob(null)
      setMappingError(null)
    } catch (err: unknown) {
      setUploadError(
        err instanceof Error ? err.message : 'Failed to upload workbook.',
      )
    } finally {
      setUploading(false)
      if (fileInputRef.current) {
        fileInputRef.current.value = ''
      }
    }
  }

  async function handleConfirmMapping(mapping: ColumnMapping) {
    if (!workbook) return
    setSavingMapping(true)
    setMappingError(null)

    try {
      const created = await createJob({
        workbook_id: workbook.workbook_id,
        mapping,
      })
      setJob(created)
      setLoginMessage(null)
      setLoginError(null)
    } catch (err: unknown) {
      setMappingError(
        err instanceof Error ? err.message : 'Failed to save column mapping.',
      )
    } finally {
      setSavingMapping(false)
    }
  }

  async function handleOpenLoginBrowser() {
    if (!job || !trackingUrl.trim()) return
    setLoginBusy(true)
    setLoginError(null)

    try {
      const res = await startManualLogin(job.job_id, trackingUrl.trim())
      setJob((prev) => (prev ? { ...prev, state: res.state, tracking_url: res.tracking_url } : prev))
      setLoginMessage(res.message)
    } catch (err: unknown) {
      setLoginError(
        err instanceof Error ? err.message : 'Failed to open login browser.',
      )
    } finally {
      setLoginBusy(false)
    }
  }

  async function handleConfirmLogin() {
    if (!job) return
    setLoginBusy(true)
    setLoginError(null)

    try {
      const res = await confirmManualLogin(job.job_id)
      setJob((prev) => (prev ? { ...prev, state: res.state } : prev))
      setLoginMessage(res.message)
    } catch (err: unknown) {
      setLoginError(
        err instanceof Error ? err.message : 'Failed to confirm login.',
      )
    } finally {
      setLoginBusy(false)
    }
  }

  return (
    <div className="min-h-screen bg-canvas text-ink">
      {/* Top Header */}
      <header className="border-b border-line bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-brand text-sm font-bold text-white">
              SA
            </div>
            <div>
              <h1 className="text-lg font-bold leading-tight text-ink">
                {health?.app ?? 'Sheet Automation'}
              </h1>
              <p className="text-xs text-muted">
                Local Excel &amp; Courier Tracking Automation
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3 text-xs">
            <span className="rounded-md border border-line bg-canvas px-2.5 py-1 text-muted">
              Workbook:{' '}
              <strong className="text-ink">
                {workbook ? workbook.filename : 'None'}
              </strong>
            </span>
            <span className="rounded-md border border-line bg-canvas px-2.5 py-1 text-muted">
              Sheet:{' '}
              <strong className="text-ink">{selectedSheet || '—'}</strong>
            </span>
            <span className="rounded-md border border-line bg-canvas px-2.5 py-1 text-muted">
              Status:{' '}
              <strong className="text-ink">
                {job ? job.state : 'Idle'}
              </strong>
            </span>
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 font-semibold ${
                connection === 'connected'
                  ? 'bg-mint text-brand'
                  : connection === 'checking'
                    ? 'bg-amber-50 text-amber-700'
                    : 'bg-red-50 text-red-700'
              }`}
              title={apiError ?? undefined}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  connection === 'connected'
                    ? 'bg-brand'
                    : connection === 'checking'
                      ? 'bg-amber-500'
                      : 'bg-red-600'
                }`}
              />
              {connection === 'connected'
                ? `API Connected (v${health?.version ?? '0.1.0'})`
                : connection === 'checking'
                  ? 'Checking API...'
                  : 'API Disconnected'}
            </span>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto max-w-7xl space-y-6 px-6 py-6">
        {/* Configuration & Controls Bar */}
        <section className="space-y-4 rounded-xl border border-line bg-white p-5">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <p className="eyebrow uppercase">Workspace</p>
              <h2 className="mt-1 text-base font-semibold text-ink">
                Upload Excel Workbook
              </h2>
              <p className="mt-1 text-sm text-muted">
                Select an <code>.xlsx</code> file (max 10 MB). Your original
                file is preserved; updates will be written to a separate copy.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <input
                ref={fileInputRef}
                type="file"
                accept=".xlsx"
                onChange={handleFileChange}
                className="hidden"
                id="workbook-upload-input"
              />
              <button
                type="button"
                className="secondary"
                disabled={uploading}
                onClick={() => fileInputRef.current?.click()}
              >
                {uploading
                  ? 'Inspecting...'
                  : workbook
                    ? 'Replace .xlsx'
                    : 'Upload .xlsx'}
              </button>
              <button type="button" className="primary" disabled>
                Start Tracking
              </button>
              <button type="button" className="secondary" disabled>
                Stop
              </button>
              <button type="button" className="secondary" disabled>
                Download Updated Excel
              </button>
            </div>
          </div>

          {uploadError && (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700"
            >
              {uploadError}
            </div>
          )}

          {workbook && (
            <div className="flex flex-wrap items-center gap-4 rounded-lg border border-line bg-canvas px-4 py-2.5 text-xs text-muted">
              <span>
                File: <strong className="text-ink">{workbook.filename}</strong>
              </span>
              <span>
                Size:{' '}
                <strong className="text-ink">
                  {(workbook.size_bytes / 1024).toFixed(1)} KB
                </strong>
              </span>
              <span>
                Worksheets:{' '}
                <strong className="text-ink">{workbook.sheets.length}</strong>
              </span>
            </div>
          )}
        </section>

        {workbook && (
          <ColumnMappingPanel
            sheets={workbook.sheets}
            selectedSheet={selectedSheet}
            onSelectSheet={setSelectedSheet}
            onConfirmMapping={handleConfirmMapping}
            saving={savingMapping}
            error={mappingError}
            persistedJob={job}
          />
        )}

        {job && (
          <section className="space-y-4 rounded-xl border border-line bg-white p-5">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <p className="eyebrow uppercase">Authorized Manual Login</p>
                <h2 className="mt-1 text-base font-semibold text-ink">
                  Courier Tracking Website &amp; Browser Session
                </h2>
                <p className="mt-1 text-sm text-muted">
                  Enter an approved HTTPS courier URL. Log in and complete any
                  OTP directly in the visible Chromium window.
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-end gap-3">
              <label className="min-w-72 flex-1 space-y-1.5 text-xs">
                <span className="font-semibold text-ink">
                  Approved HTTPS Tracking URL
                </span>
                <input
                  type="url"
                  value={trackingUrl}
                  onChange={(e) => setTrackingUrl(e.target.value)}
                  placeholder="https://www.dtdc.in/tracking.asp"
                  className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-ink"
                />
              </label>

              <button
                type="button"
                className="secondary"
                disabled={loginBusy || !trackingUrl.trim()}
                onClick={handleOpenLoginBrowser}
              >
                {loginBusy ? 'Opening...' : 'Open Login Browser'}
              </button>

              <button
                type="button"
                className="primary"
                disabled={loginBusy || job.state !== 'AWAITING_LOGIN'}
                onClick={handleConfirmLogin}
              >
                Confirm Login Complete
              </button>
            </div>

            {loginError && (
              <div
                role="alert"
                className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700"
              >
                {loginError}
              </div>
            )}

            {loginMessage && (
              <div className="rounded-lg border border-brand/30 bg-mint px-4 py-2.5 text-xs text-ink">
                {loginMessage}
              </div>
            )}
          </section>
        )}

        {/* Two-Column Activity & Preview Layout */}
        <div className="grid gap-6 lg:grid-cols-12">
          {/* Left Activity Area */}
          <section className="space-y-4 rounded-xl border border-line bg-white p-5 lg:col-span-5">
            <div>
              <p className="eyebrow uppercase">Live Activity</p>
              <h3 className="mt-1 text-base font-semibold text-ink">
                Browser Stage &amp; Progress
              </h3>
            </div>

            <div className="rounded-lg border border-line bg-canvas p-4 text-sm text-muted">
              No active job. Column mapping and tracking URL configuration will
              be added in Phase 3.
            </div>

            <div className="grid grid-cols-3 gap-3 text-center">
              <div className="rounded-lg border border-line bg-canvas p-3">
                <div className="text-lg font-bold text-ink">
                  {job ? job.total_consignments : 0}
                </div>
                <div className="text-xs text-muted">Total</div>
              </div>
              <div className="rounded-lg border border-line bg-canvas p-3">
                <div className="text-lg font-bold text-brand">0</div>
                <div className="text-xs text-muted">Success</div>
              </div>
              <div className="rounded-lg border border-line bg-canvas p-3">
                <div className="text-lg font-bold text-ink">0</div>
                <div className="text-xs text-muted">Failed</div>
              </div>
            </div>
          </section>

          {/* Right Spreadsheet Preview Area */}
          <section className="space-y-4 rounded-xl border border-line bg-white p-5 lg:col-span-7">
            <div>
              <p className="eyebrow uppercase">Workbook Preview</p>
              <h3 className="mt-1 text-base font-semibold text-ink">
                Spreadsheet Rows
              </h3>
            </div>

            <WorkbookPreview
              sheets={workbook?.sheets ?? []}
              selectedSheet={selectedSheet}
              onSelectSheet={setSelectedSheet}
            />
          </section>
        </div>
      </main>
    </div>
  )
}
