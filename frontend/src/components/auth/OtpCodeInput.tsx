import { useRef, type ClipboardEvent, type FormEvent, type KeyboardEvent } from 'react'

export function OtpCodeInput({
  digits,
  disabled = false,
  onChangeDigits,
  onComplete,
}: {
  digits: string[]
  disabled?: boolean
  onChangeDigits: (next: string[]) => void
  onComplete?: (fullCode: string) => void
}) {
  const inputRefs = useRef<Array<HTMLInputElement | null>>([])

  function focusIndex(index: number) {
    const target = inputRefs.current[Math.max(0, Math.min(5, index))]
    target?.focus()
    target?.select()
  }

  function commitDigits(next: string[], focusNextIndex?: number) {
    onChangeDigits(next)
    if (typeof focusNextIndex === 'number' && focusNextIndex >= 0 && focusNextIndex <= 5) {
      focusIndex(focusNextIndex)
    }
    const joined = next.join('')
    if (joined.length === 6 && /^[0-9]{6}$/.test(joined)) {
      onComplete?.(joined)
    }
  }

  function handleKeyDown(index: number, event: KeyboardEvent<HTMLInputElement>) {
    if (event.ctrlKey || event.metaKey || event.altKey) return
    if (event.key === 'ArrowLeft') {
      event.preventDefault()
      focusIndex(index - 1)
      return
    }
    if (event.key === 'ArrowRight') {
      event.preventDefault()
      focusIndex(index + 1)
      return
    }
    if (event.key === 'Backspace') {
      event.preventDefault()
      const next = [...digits]
      if (next[index]) {
        next[index] = ''
        commitDigits(next)
      } else if (index > 0) {
        next[index - 1] = ''
        commitDigits(next, index - 1)
      }
      return
    }
    if (event.key === 'Delete') {
      event.preventDefault()
      const next = [...digits]
      next[index] = ''
      commitDigits(next)
      return
    }
    if (event.key === 'Tab' || event.key === 'Enter') return

    // Reject all non-numeric keys immediately
    if (!/^[0-9]$/.test(event.key)) {
      event.preventDefault()
      return
    }

    event.preventDefault()
    const next = [...digits]
    next[index] = event.key
    commitDigits(next, index < 5 ? index + 1 : undefined)
  }

  function handleBeforeInput(event: FormEvent<HTMLInputElement> & { data?: string; preventDefault: () => void }) {
    const data = event.data ?? ''
    if (data && !/^[0-9]+$/.test(data)) {
      event.preventDefault()
    }
  }

  function handleChange(index: number, raw: string) {
    const cleaned = raw.replace(/\D/g, '')
    if (!cleaned) return
    const next = [...digits]
    if (cleaned.length === 1) {
      next[index] = cleaned
      commitDigits(next, index < 5 ? index + 1 : undefined)
      return
    }
    for (let offset = 0; offset < cleaned.length && index + offset < 6; offset += 1) {
      next[index + offset] = cleaned[offset]
    }
    const lastIdx = Math.min(5, index + cleaned.length - 1)
    commitDigits(next, lastIdx)
  }

  function handlePaste(event: ClipboardEvent<HTMLInputElement>) {
    event.preventDefault()
    const pasted = event.clipboardData.getData('text').replace(/\D/g, '').slice(0, 6)
    if (!pasted) return
    const next = ['', '', '', '', '', '']
    for (let i = 0; i < pasted.length; i += 1) {
      next[i] = pasted[i]
    }
    commitDigits(next, Math.min(5, pasted.length - 1))
  }

  return (
    <div className="fs-otp-grid" role="group" aria-label="6-digit numeric verification code">
      {Array.from({ length: 6 }, (_, index) => {
        const val = digits[index] || ''
        return (
          <input
            key={index}
            ref={el => {
              inputRefs.current[index] = el
            }}
            type="text"
            inputMode="numeric"
            pattern="[0-9]*"
            maxLength={1}
            autoComplete={index === 0 ? 'one-time-code' : 'off'}
            aria-label={`Verification digit ${index + 1}`}
            className={`fs-otp-box ${val ? 'filled' : ''}`}
            value={val}
            disabled={disabled}
            onKeyDown={e => handleKeyDown(index, e)}
            onBeforeInput={handleBeforeInput}
            onChange={e => handleChange(index, e.target.value)}
            onPaste={handlePaste}
          />
        )
      })}
    </div>
  )
}
