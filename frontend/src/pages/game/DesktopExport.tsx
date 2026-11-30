import { useId, type FormEvent } from 'react'

export function DesktopExport({ slug, revision }: { slug: string; revision: string }) {
  const field = useId()

  function validate(event: FormEvent<HTMLFormElement>) {
    const input = event.currentTarget.elements.namedItem('service') as HTMLInputElement
    const value = input.value.trim()
    if (!value) {
      input.value = ''
      return
    }

    try {
      const url = new URL(value)
      if (/^https:\/\/[^/?#@\\]+\/?$/i.test(value) && url.port !== '0' && url.origin.length <= 255) {
        input.value = url.origin
        return
      }
    } catch { /* Show the same correction for malformed URLs. */ }
    event.preventDefault()
    input.setCustomValidity('Enter an HTTPS origin such as https://play.example.com, or leave this field empty for offline play.')
    input.reportValidity()
  }

  return (
    <form className="panel form" aria-label="Desktop export" action={`/api/projects/${slug}/desktop/${revision}`}
      method="get" target="_blank" rel="noopener" onSubmit={validate}>
      <h3>Windows x64 app</h3>
      <p>Extract the entire ZIP and open <strong>Game.exe</strong> to play offline. Leave the service address empty to keep network access off.</p>
      <div className="field">
        <label htmlFor={field}>Shared game service (optional)</label>
        <input id={field} name="service" type="text" inputMode="url" placeholder="https://play.example.com"
          autoComplete="off" autoCapitalize="none" maxLength={255} spellCheck={false} aria-describedby={`${field}-hint`}
          onInput={event => event.currentTarget.setCustomValidity('')} />
        <p className="muted small" id={`${field}-hint`}>To offer online play, enter the HTTPS origin of your hosted game service. Players can then choose <strong>Play online</strong> from the <strong>Game</strong> menu.</p>
      </div>
      <div className="row"><button className="button" type="submit">Download Windows x64 ZIP</button></div>
    </form>
  )
}
