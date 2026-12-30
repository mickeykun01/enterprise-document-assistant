import type { ButtonHTMLAttributes } from 'react'

type ButtonVariant = 'primary' | 'subtle' | 'quiet' | 'danger'
type ButtonSize = 'regular' | 'small' | 'icon'

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: ButtonSize
}

export function Button({
  className = '',
  size = 'regular',
  variant = 'quiet',
  ...props
}: ButtonProps) {
  return (
    <button
      className={`ui-button ui-button--${variant} ui-button--${size} ${className}`.trim()}
      {...props}
    />
  )
}
