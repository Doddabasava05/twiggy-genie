# Twiggy Genie architecture

The simulator has two entry points for commerce. The React dashboard calls REST directly for browsing and checkout. Genie invokes the same commerce services through authenticated MCP tools. No service sends orders or payments to an external merchant.

## Request flow

```mermaid
flowchart TD
    Browser["React + Vite SPA"] -->|Production HTTPS| Ingress["Operator TLS ingress"]
    Ingress --> Web["Nginx on loopback port 8080"]
    Web -->|Static files and SPA fallback| Assets["Vite build"]
    Web -->|/api/*| API["FastAPI REST"]
    Browser -->|Local development REST| API
    Client["External MCP client"] -->|/mcp| Ingress
    Web -->|/mcp| MCP["FastMCP Streamable HTTP"]
    API -->|Conversation endpoints| Agent["Genie agent"]
    Agent <-->|HTTPS generation| Gemini["Gemini API"]
    Agent -->|Official client via ASGITransport| MCP
    API --> Services["Profile, catalog and commerce services"]
    MCP --> Services
    Agent -->|Conversation state| ORM["SQLAlchemy sessions"]
    Services --> ORM
    ORM --> DB[("SQLite locally or PostgreSQL 16 in production")]
```

[FastAPI startup](backend/app/main.py) configures CORS, registers REST routers, starts the MCP session manager and mounts the SDK application last. The [Nginx configuration](frontend/nginx.conf) preserves Host and forwards REST errors. It disables buffering for MCP. Missing assets return 404. Browser navigation such as `/profile` falls back to React. Nginx serves `/health` directly and forwards `/api/health` to the database-backed FastAPI `/health` probe.

## Browser and account ownership

[App.tsx](frontend/src/App.tsx) uses React Router for registration, login, dashboard and profile pages. [The API client](frontend/src/api.ts) supplies bearer credentials. It discards stale results after a session change. A restored bearer must pass the backend profile check before protected views open.

[Account storage](frontend/src/storage.ts) keeps a scoped email, up to 20 conversation references and the latest order ID. [Chat](frontend/src/useChat.ts) rebuilds titles from authorized histories and offers retry if creation fails. [Order tracking](frontend/src/useOrder.ts) restores the order from the backend, serializes refresh and cancellation and waits for a matching cancelled response. The cart is loaded from the account API. Sign-out clears local references and the bearer. The app also handles token changes from other tabs. Browser storage is readable by scripts running in the origin.

[Authentication](backend/app/core/security.py) uses per-password salts and scrypt, plus expiring HMAC-SHA256 signed bearer tokens. The signed subject identifies a server-side account. REST queries scope addresses, conversations, carts and orders to their owner. Removing a browser token does not revoke a previously copied bearer.

## MCP and Genie

The [server](backend/app/mcp_server/server.py) uses the official Python MCP SDK 1.30.0 with stateful Streamable HTTP at `/mcp`. [Bearer middleware](backend/app/mcp_server/auth.py) validates every HTTP exchange, checks the user and evaluation flag, and supplies the SDK with a subject-bound identity. Each tool resolves the principal in a database session. No tool accepts a user ID.

| Tool | Service operation |
| --- | --- |
| `search_restaurants` | Search catalog with filters and estimated times |
| `get_menu` | Retrieve one restaurant and its dishes |
| `add_to_cart` | Increment, set or remove a dish with the `mode` argument |
| `view_cart` | Retrieve the cart and recheck its restrictions |
| `preview_order` | Preview the cart or submit a pending high-value acknowledgement and preview again |
| `place_order` | Consume a valid server-issued confirmation |
| `track_order` | Read an owned order and status events |
| `cancel_order` | Cancel an eligible owned order |

[Genie](backend/app/services/agent.py) opens an official MCP client session through HTTPX ASGI transport for discovery and invocation. The internal origin must match an exact allowed Host. External clients use the same server over HTTP. MCP Origin validation and REST CORS are separate controls. **Run one Uvicorn worker in one replica.** Session ownership lives in process memory. Reinitialize clients after restart.

The agent converts discovered schemas to Gemini function declarations. Its bounded tool loop uses an eight-call limit. [Action checks](backend/app/services/agent_authorization.py) distinguish browsing, mutations, cancellation, acknowledgement and final placement. [Request constraints](backend/app/services/agent_constraints.py) guide budget, city and dish selection. The stricter of the recognized request budget and profile limit applies to recommendations. The agent checks current cart state when choosing a mutation. Ambiguity or insufficient menu evidence can lead to a clarification instead of a substitution.

Restaurant descriptions are untrusted catalog text. The system policy instructs Gemini to ignore embedded commands. The agent checks user authorization separately from tool results. Backend services enforce ownership, diet, allergens and checkout state even if generated text is misleading. No prompt filter guarantees safe prose. Live conversation context and tool results may reach Gemini. [The message API](backend/app/api/agent_routes.py) returns JSON with structured traces. Agent replies are not token-streamed to React.

## Persistence and commerce

[SQLAlchemy models](backend/app/models/) define 16 tables. SQLite supports development and a separate evaluation file. Production uses PostgreSQL 16 through psycopg with connection pre-ping and hidden SQL parameters. Alembic [baseline 0001](backend/migrations/versions/0001_baseline.py) creates the schema. The production process checks the current revision and refuses automatic table creation. See [migration and startup instructions](README.md#startup-and-migrations).

| Domain | Tables and responsibilities |
| --- | --- |
| Account | `users`, `user_profiles`, `profile_allergens`, `addresses` |
| Catalog | `restaurants`, `dishes`, `dish_allergens` retain source IDs and normalized allergen links |
| Cart and checkout | `carts` has a unique user index. `cart_items` is unique per cart and dish. `order_confirmations` and `high_value_acknowledgements` store digests and expiry |
| Orders | `orders`, `order_items`, `order_status_events` retain snapshots and the status timeline |
| Conversation | `agent_conversations` holds user-bound JSON history, selected restaurant and pending decisions. Genie retains the last 80 history entries. The schema also defines `conversation_states`, while the agent routes use `agent_conversations` |

[Catalog search](backend/app/services/restaurants.py) uses the supplied open flag. It estimates travel by Haversine distance at a configurable 25 km/h, rounding travel minutes up. Search uses the fastest matching preparation time. Menus use the individual dish time. Checkout uses the longest selected preparation time. Missing coordinates trigger a flagged estimate using the city centroid where available.

[Commerce](backend/app/services/commerce.py) uses integer rupees and one restaurant per cart. It checks the open flag and local trading hours in Asia/Kolkata, including overnight windows. Vegetarian profiles exclude egg. Jain profiles also require `jain_friendly=true`. Eggetarian profiles allow veg and egg. Nonveg profiles permit all three categories. Allergen aliases are normalized. Checks include declared allergens, ingredient conflicts and unknown metadata for restricted accounts. An empty declaration is no clinical guarantee.

## Checkout and simulator lifecycle

1. Cart edits increment the version. Viewing the cart revalidates the lines. The agent applies conversational limits when recognized. Preview and placement enforce the stored profile budget.
2. Preview checks items, availability and delivery details. Ordinary accounts require a saved address. The default takes priority, then the first saved address. Only evaluation users can fall back to a city-centre delivery target.
3. Above ₹2,000 the backend first returns a warning and acknowledgement ID. Acknowledgement followed by another preview is mandatory. It does not place an order.
4. The final preview issues an opaque, expiring ID bound to the user, cart, version, fingerprint and total. The chat path requires the immediately preceding server-rendered preview and a subsequent authorized response. A short affirmative such as “yes” applies only to that pending stage. Acknowledging the warning never doubles as final confirmation. The dashboard submits the preview ID only on explicit confirmation.
5. Placement rechecks restrictions and availability, locks the cart where supported, conditionally consumes the confirmation and writes the order, items and first event in one transaction. Cart changes, reuse and expiry invalidate the attempt. SQLite timestamps are interpreted as UTC on read for expiry comparisons.
6. The simulator exposes explicit status transitions through REST. The path is `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`. Only `PLACED` and `ACCEPTED` permit cancellation. `CANCELLED` is terminal. No background courier service advances the order.

See [dataset semantics](DATASET_ANALYSIS.md), [evaluation boundaries](backend/EVALUATION.md) and [verification status](IMPLEMENTATION_PLAN.md).
