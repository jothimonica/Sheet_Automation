import { useEffect, useState } from 'react'
import type {
  ColumnMapping,
  JobSummaryResponse,
  TrackingFieldKey,
} from '../types/job'
import { TRACKING_FIELDS } from '../types/job'
import type { SheetPreview } from '../types/workbook'

interface ColumnMappingPanelProps {
  sheets: SheetPreview[]
  selectedSheet: string
  onSelectSheet: (sheetName: string) => void
  onConfirmMapping: (mapping: ColumnMapping) => Promise<void>
  saving: boolean
  error: string | null
  persistedJob: JobSummaryResponse | null
}

export function ColumnMappingPanel({
  sheets,
  selectedSheet,
  onSelectSheet,
  onConfirmMapping,
  saving,
  error,
  persistedJob,
}: ColumnMappingPanelProps) {
  const activeSheet =
    sheets.find((sheet) => sheet.name === selectedSheet) ?? sheets[0]

  const [consignmentCol, setConsignmentCol] = useState<number>(1)
  const [destinations, setDestinations] = useState<
    Partial<Record<TrackingFieldKey, number>>
  >({})

  useEffect(() => {
    if (!activeSheet || activeSheet.columns.length === 0) return

    const firstCol = activeSheet.columns[0].index
    const matchedConsignment = activeSheet.columns.find((col) =>
      /consignment|awb|docket|tracking/i.test(col.header),
    )
    const chosenConsignment = matchedConsignment?.index ?? firstCol
    setConsignmentCol(chosenConsignment)

    const nextDest: Partial<Record<TrackingFieldKey, number>> = {}
    const used = new Set<number>([chosenConsignment])

    for (const col of activeSheet.columns) {
      if (used.has(col.index)) continue
      if (!nextDest.status && /status/i.test(col.header)) {
        nextDest.status = col.index
        used.add(col.index)
      } else if (!nextDest.delivery_date && /date/i.test(col.header)) {
        nextDest.delivery_date = col.index
        used.add(col.index)
      } else if (!nextDest.location && /location|city|hub/i.test(col.header)) {
        nextDest.location = col.index
        used.add(col.index)
      } else if (!nextDest.remarks && /remark|detail|note/i.test(col.header)) {
        nextDest.remarks = col.index
        used.add(col.index)
      }
    }

    setDestinations(nextDest)
  }, [activeSheet?.name])

  if (!activeSheet) return null

  const mappedCount = Object.values(destinations).filter(
    (v): v is number => typeof v === 'number',
  ).length

  function handleDestinationChange(key: TrackingFieldKey, rawValue: string) {
    setDestinations((prev) => {
      const next = { ...prev }
      if (!rawValue) {
        delete next[key]
      } else {
        next[key] = Number(rawValue)
      }
      return next
    })
  }

  async function handleConfirm() {
    if (!activeSheet) return
    await onConfirmMapping({
      sheet_name: activeSheet.name,
      consignment_column: consignmentCol,
      destination_columns: destinations,
    })
  }

  return (
    <section className="space-y-4 rounded-xl border border-line bg-white p-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="eyebrow uppercase">Column Mapping</p>
          <h2 className="mt-1 text-base font-semibold text-ink">
            Select Worksheet, Consignment Column &amp; Output Columns
          </h2>
          <p className="mt-1 text-sm text-muted">
            Map the input consignment column and at least one destination
            column to update.
          </p>
        </div>

        <button
          type="button"
          className="primary"
          disabled={saving || activeSheet.columns.length < 2 || mappedCount === 0}
          onClick={handleConfirm}
        >
          {saving ? 'Saving Mapping...' : 'Confirm Mapping'}
        </button>
      </div>

      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {/* Worksheet Selector */}
        <label className="block space-y-1.5 text-xs">
          <span className="font-semibold text-ink">Worksheet</span>
          <select
            value={activeSheet.name}
            onChange={(e) => onSelectSheet(e.target.value)}
            className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-ink"
          >
            {sheets.map((sheet) => (
              <option key={sheet.name} value={sheet.name}>
                {sheet.name} ({Math.max(0, sheet.total_rows - 1)} rows)
              </option>
            ))}
          </select>
        </label>

        {/* Consignment Column Selector */}
        <label className="block space-y-1.5 text-xs">
          <span className="font-semibold text-ink">
            Consignment Number Column
          </span>
          <select
            value={consignmentCol}
            onChange={(e) => {
              const nextCol = Number(e.target.value)
              setConsignmentCol(nextCol)
              setDestinations((prev) => {
                const cleaned: Partial<Record<TrackingFieldKey, number>> = {}
                for (const [k, v] of Object.entries(prev)) {
                  if (v !== nextCol) {
                    cleaned[k as TrackingFieldKey] = v
                  }
                }
                return cleaned
              })
            }}
            className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-ink"
          >
            {activeSheet.columns.map((col) => (
              <option key={col.index} value={col.index}>
                {col.letter}: {col.header}
              </option>
            ))}
          </select>
        </label>
      </div>

      {/* Destination Output Columns */}
      <div className="space-y-2">
        <p className="text-xs font-semibold text-ink">
          Destination Tracking Fields
        </p>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {TRACKING_FIELDS.map((field) => {
            const selectedVal = destinations[field.key] ?? ''
            return (
              <label
                key={field.key}
                className="block space-y-1 rounded-lg border border-line bg-canvas p-3 text-xs"
              >
                <span className="font-medium text-muted">{field.label}</span>
                <select
                  value={selectedVal}
                  onChange={(e) =>
                    handleDestinationChange(field.key, e.target.value)
                  }
                  className="w-full rounded-md border border-line bg-white px-2.5 py-1.5 text-xs text-ink"
                >
                  <option value="">Do not map</option>
                  {activeSheet.columns
                    .filter((col) => col.index !== consignmentCol)
                    .map((col) => (
                      <option key={col.index} value={col.index}>
                        {col.letter}: {col.header}
                      </option>
                    ))}
                </select>
              </label>
            )
          })}
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700"
        >
          {error}
        </div>
      )}

      {persistedJob && (
        <div className="flex flex-wrap items-center gap-4 rounded-lg border border-brand/30 bg-mint px-4 py-2.5 text-xs text-ink">
          <span>
            Job Created:{' '}
            <strong className="font-mono text-brand">
              {persistedJob.job_id.slice(0, 8)}
            </strong>
          </span>
          <span>
            Consignments:{' '}
            <strong>{persistedJob.total_consignments}</strong>
          </span>
          <span>
            Blank Rows: <strong>{persistedJob.blank_rows}</strong>
          </span>
          <span>
            Duplicates: <strong>{persistedJob.duplicate_count}</strong>
          </span>
        </div>
      )}
    </section>
  )
}
