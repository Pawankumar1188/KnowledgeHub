import { useCallback, useEffect, useRef, useState } from 'react'

/** Copies text to the clipboard and reports which item was copied for `duration` ms. */
export default function useCopyFeedback(duration = 1500) {
  const [copiedKey, setCopiedKey] = useState(null)
  const timer = useRef(null)
  useEffect(() => () => clearTimeout(timer.current), [])

  const copy = useCallback((key, text) => {
    navigator.clipboard?.writeText(text).then(() => {
      setCopiedKey(key)
      clearTimeout(timer.current)
      timer.current = setTimeout(() => setCopiedKey(null), duration)
    }).catch(() => {})
  }, [duration])

  return [copiedKey, copy]
}
