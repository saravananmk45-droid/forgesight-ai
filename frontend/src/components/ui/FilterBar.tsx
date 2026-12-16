import type { ReactNode } from 'react'
import { Search, X } from 'lucide-react'
import { ActionButton } from './ActionButton'

export interface FilterSelectOption {
  value: string
  label: string
}

export interface FilterSelectConfig {
  id: string
  label: string
  value: string
  options: FilterSelectOption[]
  onChange: (value: string) => void
}

export function FilterBar({
  searchValue,
  onSearchChange,
  searchPlaceholder = 'Search records…',
  searchLabel = 'Search',
  selects = [],
  onReset,
  actions,
}: {
  searchValue?: string
  onSearchChange?: (value: string) => void
  searchPlaceholder?: string
  searchLabel?: string
  selects?: FilterSelectConfig[]
  onReset?: () => void
  actions?: ReactNode
}) {
  const hasActiveFilter =
    Boolean(searchValue?.trim()) || selects.some(select => Boolean(select.value))

  return (
    <div className="fs-filter-bar" role="search" aria-label={searchLabel}>
      {onSearchChange && (
        <label className="fs-filter-field">
          <span>{searchLabel}</span>
          <div className="fs-filter-input-wrap">
            <Search size={17} />
            <input
              type="search"
              value={searchValue ?? ''}
              onChange={event => onSearchChange(event.target.value)}
              placeholder={searchPlaceholder}
              aria-label={searchLabel}
            />
          </div>
        </label>
      )}
      {selects.map(select => (
        <label key={select.id} className="fs-filter-field" htmlFor={select.id}>
          <span>{select.label}</span>
          <select
            id={select.id}
            value={select.value}
            onChange={event => select.onChange(event.target.value)}
          >
            {select.options.map(option => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      ))}
      {onReset && hasActiveFilter && (
        <ActionButton variant="ghost" onClick={onReset}>
          <X size={16} /> Clear Filters
        </ActionButton>
      )}
      {actions}
    </div>
  )
}
