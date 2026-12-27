import { groupOptions, optionDetails } from './components/menuOptions'
import type { DemoView } from './types'

export function DemoPicks({ view, send, disabled }: {
  view: DemoView
  send?: (command: string) => void
  disabled: boolean
}) {
  const first = view.picks[0]
  return <section className="demo-picks" aria-label={view.heading}>
    <h3>{view.heading}</h3>
    {!view.search && <small>{first.cuisine} · ★ {first.rating.toFixed(1)} · {first.is_open ? 'Open at search' : 'Closed'}</small>}
    <ol>
      {groupOptions(view.picks).map(({ name, options }) => {
        const lead = options[0].item
        return <li key={lead.dish_id}>
          <span className="pick-number">{options[0].number}</span>
          <div>
            <strong>{name}</strong>
            {view.search && <>
              <div>{lead.restaurant} · {lead.cuisine}</div>
              <small>★ {lead.rating.toFixed(1)} · {lead.is_open ? 'Open at search' : 'Closed'}</small>
            </>}
            {options.map(({ item: pick, number }) =>
              <div key={pick.dish_id} className="chat-dish-option">
                <div className="pick-name">
                  {options.length > 1 && <span>Option {number} · #{pick.dish_id}</span>}
                  <b>₹{pick.price}</b>
                </div>
                <small>{optionDetails(pick)}</small>
                {send && pick.is_open && <div className="pick-actions">
                  {view.search && <button disabled={disabled} onClick={() => send('Menu ' + pick.restaurant_id)}>View menu</button>}
                  <button disabled={disabled} aria-label={`Add ${name} from ${pick.restaurant} — ₹${pick.price} (${pick.dish_id})`}
                    onClick={() => send('Add ' + pick.dish_id)}>+ Add to cart</button>
                </div>}
              </div>)}
          </div>
        </li>
      })}
    </ol>
  </section>
}
