import { createContext, useContext, useEffect, useRef } from 'react'
import { ChevronDown, LogOut } from 'lucide-react'
import type { PolyGenUser } from '../lib/auth'

type Account = { user: PolyGenUser; signOut: () => void; busy: boolean }
export const AccountContext = createContext<Account | null>(null)

export function Wordmark() {
  return (
    <span className="wordmark">
      <img src="/favicon.svg" alt="" width="30" height="34" />
      PolyGen
    </span>
  )
}

export function AccountMenu() {
  const account = useContext(AccountContext)
  const menu = useRef<HTMLDetailsElement>(null)
  useEffect(() => {
    const close = (event: Event) => {
      if (menu.current && !menu.current.contains(event.target as Node)) menu.current.open = false
    }
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && menu.current?.open) {
        menu.current.open = false
        menu.current.querySelector('summary')?.focus()
      }
    }
    document.addEventListener('pointerdown', close)
    document.addEventListener('focusin', close)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', close)
      document.removeEventListener('focusin', close)
      document.removeEventListener('keydown', escape)
    }
  }, [])
  if (!account) return null
  const { user, busy, signOut } = account
  return (
    <details className="account" ref={menu}>
      <summary aria-label="Account menu" title="Account">
        <span>{(user.display_name || user.email).trim().slice(0, 1).toUpperCase()}</span>
        <ChevronDown size={14} />
      </summary>
      <div className="account-menu">
        <strong>{user.display_name}</strong>
        <small>{user.email}</small>
        <button type="button" disabled={busy} onClick={signOut}>
          <LogOut size={16} />
          Sign out
        </button>
      </div>
    </details>
  )
}
