import { useCallback, useEffect, useRef, useState } from 'react'

function readValue<T>(
  key: string,
  fallback: T,
  isValid: (value: unknown) => value is T,
) {
  try {
    const stored = window.localStorage.getItem(key)
    if (!stored) return fallback
    const parsed: unknown = JSON.parse(stored)
    return isValid(parsed) ? parsed : fallback
  } catch {
    return fallback
  }
}

export function usePersistentState<T>(
  key: string,
  fallback: T,
  isValid: (value: unknown) => value is T,
  onStorageError: () => void,
) {
  const [value, setValue] = useState(() => readValue(key, fallback, isValid))
  const currentValue = useRef(value)
  const errorHandler = useRef(onStorageError)

  useEffect(() => {
    errorHandler.current = onStorageError
  }, [onStorageError])

  const updateValue = useCallback(
    (update: T | ((currentValue: T) => T)) => {
      const nextValue =
        typeof update === 'function'
          ? (update as (currentValue: T) => T)(currentValue.current)
          : update
      currentValue.current = nextValue
      setValue(nextValue)
      try {
        window.localStorage.setItem(key, JSON.stringify(nextValue))
      } catch {
        errorHandler.current()
      }
    },
    [key],
  )

  return [value, updateValue] as const
}
