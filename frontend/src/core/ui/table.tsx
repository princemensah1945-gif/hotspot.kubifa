import { RefreshCw } from 'lucide-react'
import type { Key, ReactNode } from 'react'

import { styles } from '../global_theme/styles'

export interface TableColumn<T> {
  key: string
  header: string
  render: (row: T) => ReactNode
  /** Extra classes for this column's body cells. */
  className?: string
  /** Extra classes for this column's header cell. */
  headerClassName?: string
}

export interface TableProps<T> {
  columns: TableColumn<T>[]
  rows: T[]
  getRowKey: (row: T) => Key
  isLoading?: boolean
  loadingRows?: number
  emptyState?: ReactNode
  className?: string
  tableClassName?: string
  rowClassName?: string
  title?: ReactNode
  actions?: ReactNode
  notice?: ReactNode
  limit?: number
}


/**
 * Reusable table shell.
 *
 * Callers describe their columns (`header` + `render`), supply the rows and a
 * key extractor, and optionally an empty state. Loading and empty rendering are
 * handled here so feature tables stay declarative.
 */
export function Table<T,>({
  columns,
  rows,
  getRowKey,
  isLoading = false,
  loadingRows = 4,
  emptyState = null,
  className = '',
  tableClassName = '',
  rowClassName = '',
  title,
  actions,
  notice,
  limit,
}: TableProps<T>) {
  const visibleRows = limit && limit > 0 ? rows.slice(0, limit) : rows
  const showSkeleton = isLoading && visibleRows.length === 0

  return (
    <div className={className}>
      {title || actions ? (
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
          <div className="flex items-center gap-3">
            {title ? (
              <h2 className={`m-0 ${styles.table.title}`}>
                {title}
              </h2>
            ) : null}
            {isLoading ? (
              <RefreshCw
                className="h-4 w-4 animate-spin text-[var(--muted)]"
                aria-label="Loading"
              />
            ) : null}
          </div>
          {actions ? <div>{actions}</div> : null}
        </div>
      ) : null}

      {notice}

      <div className="overflow-x-auto">
        <table className={`w-full border-collapse text-sm ${tableClassName}`}>
        <thead>
          <tr className="border-b border-[var(--text)]">
            {columns.map((column) => (
              <th
                key={column.key}
                className={`${styles.table.header} px-5 py-4 text-left align-middle whitespace-nowrap ${column.headerClassName ?? ''}`}
              >
                {column.header}
              </th>
            ))}
          </tr>
        </thead>

        <tbody className="divide-y divide-[var(--text)]">
          {showSkeleton
            ? Array.from({ length: loadingRows }, (_, index) => (
                <tr key={`skeleton-${index}`}>
                  <td className="px-5 py-4" colSpan={columns.length}>
                    <div className="h-4 w-full animate-pulse rounded bg-[var(--bg-soft)]" />
                  </td>
                </tr>
              ))
            : null}

          {!showSkeleton && visibleRows.length === 0 ? (
            <tr>
              <td className="px-5 py-14" colSpan={columns.length}>
                {emptyState}
              </td>
            </tr>
          ) : null}

          {!showSkeleton
            ? visibleRows.map((row) => (
                <tr key={getRowKey(row)} className={rowClassName}>
                  {columns.map((column) => (
                    <td
                      key={column.key}
                      className={`px-5 py-4 align-middle text-left ${column.className ?? ''}`}
                    >
                      {column.render(row)}
                    </td>
                  ))}
                </tr>
              ))
            : null}
        </tbody>
        </table>
      </div>
    </div>
  )
}

