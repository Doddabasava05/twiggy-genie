// Only store pointers to server-owned content. Older unscoped values have no provable owner.
export function read(key: string) {
  try { return localStorage.getItem(key) } catch { return null }
}

export function write(key: string, value: string | null) {
  try {
    if (value === null) localStorage.removeItem(key)
    else localStorage.setItem(key, value)
  } catch {
    // Quota or privacy settings must not turn successful backend actions into failures.
    try { localStorage.removeItem(key) } catch { /* unavailable */ }
  }
}

export function discardLegacy() {
  for (const key of ['twiggy.conversations', 'twiggy.lastOrder', 'twiggy.email']) write(key, null)
}

export function validId(value: unknown): value is string {
  return typeof value === 'string' && /^[a-zA-Z0-9_-]{1,128}$/.test(value)
}

export function account(id: string) {
  const prefix = 'twiggy.v2.' + id + '.'
  const chats = prefix + 'conversations'
  const order = prefix + 'lastOrder'
  const email = prefix + 'email'
  return {
    email: () => read(email) || '',
    saveEmail: (address: string) => write(email, address),
    conversations(): string[] {
      try {
        const ids: unknown = JSON.parse(read(chats) || '[]')
        if (Array.isArray(ids)) return [...new Set(ids.filter(validId))].slice(0, 20)
      } catch { /* discard unreadable cache */ }
      write(chats, null)
      return []
    },
    saveChats: (ids: string[]) => write(chats, JSON.stringify(ids.slice(0, 20))),
    lastOrder() {
      const value = read(order)
      return validId(value) ? value : null
    },
    saveOrder: (value: string | null) => write(order, value),
    clear() { for (const key of [chats, order, email]) write(key, null) },
  }
}
