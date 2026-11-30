import type { ReactNode } from 'react'
import { useSearchParams } from 'react-router'

export interface Tab {
  id: string
  label: string
  /** A small count shown beside the label, when it is not zero. */
  count?: number
  content: ReactNode
}

/** Tabs that keep the open one in the address (?tab=history), so a reload or a shared link lands on it. */
export function Tabs({ tabs }: { tabs: Tab[] }) {
  const [params, setParams] = useSearchParams()
  const open = tabs.find((tab) => tab.id === params.get('tab')) ?? tabs[0]

  return (
    <>
      <div className="tabs" role="tablist">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            id={`tab-${tab.id}`}
            aria-selected={tab.id === open.id}
            aria-controls="tab-panel"
            className="tabs__tab"
            onClick={() => setParams(tab.id === tabs[0].id ? {} : { tab: tab.id }, { replace: true })}
          >
            {tab.label}
            {tab.count ? <span className="tabs__count">{tab.count}</span> : null}
          </button>
        ))}
      </div>
      <div id="tab-panel" role="tabpanel" aria-labelledby={`tab-${open.id}`} className="stack stack--loose">
        {open.content}
      </div>
    </>
  )
}
