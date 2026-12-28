import type { SheetPreview } from '../types/workbook'

interface WorkbookPreviewProps {
  sheets: SheetPreview[]
  selectedSheet: string
  onSelectSheet: (sheetName: string) => void
}

export function WorkbookPreview({
  sheets,
  selectedSheet,
  onSelectSheet,
}: WorkbookPreviewProps) {
  const activeSheet =
    sheets.find((sheet) => sheet.name === selectedSheet) ?? sheets[0]

  if (!activeSheet) {
    return (
      <div className="flex min-h-56 items-center justify-center rounded-lg border border-dashed border-line bg-canvas p-6 text-center text-sm text-muted">
        Upload an .xlsx workbook to inspect sheets, headers, and rows.
      </div>
    )
  }

  return (
    <div className="space-y-3">
      {/* Worksheet Tabs & Metadata */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          {sheets.map((sheet) => {
            const isActive = sheet.name === activeSheet.name
            return (
              <button
                key={sheet.name}
                type="button"
                onClick={() => onSelectSheet(sheet.name)}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                  isActive
                    ? 'bg-brand text-white'
                    : 'border border-line bg-canvas text-ink hover:bg-mint'
                }`}
              >
                {sheet.name}
              </button>
            )
          })}
        </div>
        <span className="text-xs text-muted">
          Showing {activeSheet.rows.length} of{' '}
          {Math.max(0, activeSheet.total_rows - 1)} data rows
        </span>
      </div>

      {/* Preview Table */}
      {activeSheet.columns.length === 0 ? (
        <div className="rounded-lg border border-line bg-canvas p-6 text-center text-sm text-muted">
          Worksheet &ldquo;{activeSheet.name}&rdquo; is empty.
        </div>
      ) : (
        <div className="max-h-96 overflow-auto rounded-lg border border-line">
          <table className="w-full border-collapse text-left text-xs">
            <thead className="sticky top-0 bg-canvas text-muted">
              <tr className="border-b border-line">
                <th className="w-12 border-r border-line px-3 py-2 font-semibold">
                  Row
                </th>
                {activeSheet.columns.map((col) => (
                  <th
                    key={col.index}
                    className="min-w-28 border-r border-line px-3 py-2 font-semibold last:border-r-0"
                  >
                    <span className="mr-1.5 text-[10px] font-bold text-brand">
                      {col.letter}
                    </span>
                    <span className="text-ink">{col.header}</span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line bg-white">
              {activeSheet.rows.length === 0 ? (
                <tr>
                  <td
                    colSpan={activeSheet.columns.length + 1}
                    className="px-3 py-6 text-center text-muted"
                  >
                    Header row only — no data rows found.
                  </td>
                </tr>
              ) : (
                activeSheet.rows.map((row) => (
                  <tr key={row.row_number} className="hover:bg-canvas/70">
                    <td className="border-r border-line bg-canvas/50 px-3 py-2 font-mono text-[11px] text-muted">
                      {row.row_number}
                    </td>
                    {activeSheet.columns.map((col, idx) => (
                      <td
                        key={col.index}
                        className="border-r border-line px-3 py-2 text-ink last:border-r-0"
                      >
                        {row.values[idx] || (
                          <span className="text-muted/50">—</span>
                        )}
                      </td>
                    ))}
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
