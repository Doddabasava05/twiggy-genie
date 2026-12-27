import { useEffect, useRef, useState } from 'react'
import { api } from './api'
import { validId, type account } from './storage'
import type { ChatMessage, Trace } from './types'

type Conversation = { id: string; title: string }

async function history(id: string) {
  const data = await api.history(id)
  if (data.conversation_id !== id) throw new Error('Unexpected conversation response.')
  return data.messages
}

export function useChat(cache: ReturnType<typeof account>, refreshCart: () => Promise<void>) {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [traces, setTraces] = useState<Trace[]>([])
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [active, setActive] = useState('')
  const [draft, setDraft] = useState('')
  const [pending, setPending] = useState('')
  const [error, setError] = useState('')
  const [retry, setRetry] = useState<string | null>(null)
  const locked = useRef(false)
  const mounted = useRef(false)

  useEffect(() => {
    mounted.current = true
    let alive = true
    const ids = cache.conversations()
    if (ids.length) {
      locked.current = true
      setPending('Restoring conversations…')
      // Rebuild titles only from histories authorized by the current bearer.
      Promise.allSettled(ids.map(history)).then(results => {
        if (!alive) return
        const restored: Conversation[] = []
        results.forEach((result, index) => {
          if (result.status !== 'fulfilled') return
          const rows = result.value
          if (!restored.length) {
            setActive(ids[index])
            setMessages(rows)
          }
          const title = rows.find(m => m.role === 'user')?.content.slice(0, 28)
          restored.push({ id: ids[index], title: title || 'New conversation' })
        })
        setConversations(restored)
        if (restored.length !== ids.length) setError('Some conversations could not be restored.')
        locked.current = false
        setPending('')
      })
    }
    return () => { alive = false; mounted.current = false }
  }, [cache])

  async function run(text: string, selected?: string) {
    if (locked.current) return
    locked.current = true
    setError('')
    setRetry(null)
    let id = selected || (text ? active : '')
    try {
      if (selected) {
        setPending('Loading conversation…')
        setMessages(await history(selected))
        setDraft('')
        setActive(selected)
        setTraces([])
        return
      }
      if (!id) {
        setPending('Starting conversation…')
        const created = await api.createConversation()
        if (!mounted.current) return
        if (!validId(created?.conversation_id)) throw new Error('Missing conversation ID.')
        id = created.conversation_id
        const next = [{ id, title: text.slice(0, 28) || 'New conversation' }, ...conversations]
        setConversations(next)
        cache.saveChats(next.map(c => c.id))
        setActive(id)
        setDraft('')
        setMessages([])
        setTraces([])
      }
      if (!text) return
      setPending('Genie is thinking')
      setDraft('')
      setTraces([{ type: 'agent_started', tool: 'agent' }])
      setMessages(prev => [...prev, { role: 'user', content: text }])
      const reply = await api.message(id, text)
      if (!mounted.current) return
      if (reply.conversation_id !== id) throw new Error('Unexpected conversation response.')
      setMessages(prev => [...prev, { role: 'assistant', content: reply.response, demo: reply.demo, recommendations: reply.recommendations }])
      setTraces(reply.traces)
      await refreshCart()
    } catch (err) {
      if (!mounted.current) return
      setError((err as Error).message)
      if (!id) {
        setRetry(text)
        if (text) setDraft(text)
      } else if (!selected) {
        setTraces([{ type: 'agent_failed', tool: 'agent', status: 'error' }])
        setMessages(prev => [...prev, { role: 'assistant', content: 'I couldn’t complete that just now. Please try again.' }])
      }
    } finally {
      locked.current = false
      setPending('')
    }
  }

  return {
    messages, traces, conversations, active, draft, pending, error,
    setDraft(value: string) { setRetry(null); setDraft(value) },
    dismiss() { setError(''); setRetry(null) },
    retry: retry === null ? null : () => run(retry),
    select: (id: string) => run('', id),
    create: () => run(''),
    send(value = draft) { if (value.trim()) void run(value.trim()) },
  }
}
