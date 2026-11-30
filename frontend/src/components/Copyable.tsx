import { useState } from 'react'

/** Copies text, falling back to nothing if the browser refuses. Returns whether it worked. */
export async function copyText(value: string) {
  try {
    await navigator.clipboard.writeText(value)
    return true
  } catch {
    return false
  }
}

/** A value shown in full with a button that copies it. */
export function Copyable({ value, block = false, label = 'Copy' }: { value: string; block?: boolean; label?: string }) {
  const [copied, setCopied] = useState(false)

  async function copy() {
    if (await copyText(value)) {
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    }
  }

  return (
    <div className="copyable">
      {block ? <pre>{value}</pre> : <code>{value}</code>}
      <button type="button" className="button button--quiet button--small" onClick={copy}>
        {copied ? 'Copied' : label}
      </button>
    </div>
  )
}
