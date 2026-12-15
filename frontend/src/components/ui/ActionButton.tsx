import type { ButtonHTMLAttributes, ReactNode } from 'react'

export type ActionButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger'

export function ActionButton({
  variant = 'primary',
  children,
  className = '',
  type = 'button',
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ActionButtonVariant
  children: ReactNode
}) {
  return (
    <button
      type={type}
      className={`fs-btn fs-btn-${variant} ${className}`.trim()}
      {...rest}
    >
      {children}
    </button>
  )
}
