import { useCallback, useState } from 'react'
import { useToast } from '../components/Toast.tsx'

/**
 * Runs one request at a time and keeps its error message. Pass `done` to
 * confirm success with a short message. `run` resolves to true if it worked.
 */
export function useAction() {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const run = useCallback(
    async (work: () => Promise<unknown>, done?: string) => {
      setBusy(true)
      setError('')
      try {
        await work()
        if (done) toast(done)
        return true
      } catch (problem) {
        setError(problem instanceof Error ? problem.message : 'Something went wrong.')
        return false
      } finally {
        setBusy(false)
      }
    },
    [toast],
  )

  return { busy, error, run }
}
