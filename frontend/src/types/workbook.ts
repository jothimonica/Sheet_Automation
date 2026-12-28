export interface ColumnInfo {
  index: number
  letter: string
  header: string
}

export interface WorkbookRow {
  row_number: number
  values: string[]
}

export interface SheetPreview {
  name: string
  total_rows: number
  header_row: number
  columns: ColumnInfo[]
  rows: WorkbookRow[]
}

export interface WorkbookUploadResponse {
  workbook_id: string
  filename: string
  size_bytes: number
  sheets: SheetPreview[]
}
