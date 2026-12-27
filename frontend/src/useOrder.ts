import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'
import type { DemoView, Order } from './types'
import type { account } from './storage'

export function useOrder(cache: ReturnType<typeof account>, chat?: DemoView) {
  const [order, setOrder] = useState<Order | null>(null)
  const [pending, setPending] = useState<'refresh' | 'cancel' | null>(null)
  const [error, setError] = useState('')
  const version = useRef(0)
  const locked = useRef(false)

  const invalidate = useCallback(() => {
    version.current++
    locked.current = false
  }, [])

  const placed = useCallback((next: Order) => {
    invalidate()
    setPending(null)
    setError('')
    setOrder(next)
    cache.saveOrder(next.id)
  }, [cache, invalidate])

  const request = useCallback(async (id: string | null, action: 'refresh' | 'cancel') => {
    if (!id || locked.current) return
    locked.current = true
    const current = ++version.current
    setPending(action)
    setError('')
    try {
      const result = action === 'cancel' ? await api.cancel(id) : await api.order(id)
      if (current !== version.current) return
      if (result.id !== id || (action === 'cancel' && result.status !== 'CANCELLED')) {
        throw new Error('Unexpected order response. Refresh the order to check its status.')
      }
      setOrder(result)
    } catch (err) {
      if (current === version.current) {
        const message = action === 'cancel' ? 'Cancellation not confirmed.' : 'Could not load order.'
        setError(message + ' ' + (err as Error).message)
      }
    } finally {
      if (current === version.current) {
        locked.current = false
        setPending(null)
      }
    }
  }, [])

  useEffect(() => {
    // Chat orders come from the authorized transcript, never from the dashboard cache.
    void request(chat ? chat.order_id ?? null : cache.lastOrder(), 'refresh')
    return invalidate
  }, [cache, request, invalidate, chat])

  return {
    order, pending, error, placed,
    refresh: () => request(chat ? chat.order_id ?? null : order?.id ?? cache.lastOrder(), 'refresh'),
    cancel: () => order && ['PLACED', 'ACCEPTED'].includes(order.status) && request(order.id, 'cancel'),
  }
}
