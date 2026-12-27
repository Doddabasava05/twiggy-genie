"""Deterministic assistant for the isolated launcher only. All commerce goes through MCP."""
import re

from app.services.agent import GenieAgent, _checkout_authorization, _preview_reply, dish_details, safe_menu
from app.services.agent_authorization import (
    clearly_acknowledges_high_value, clearly_confirms, explicitly_requests_cancel,
    explicitly_requests_cart_change,
)
from app.services.agent_constraints import budget_limit

HELP = ('Try "Find Jain-friendly food", "Show South Indian restaurants", "Find dosa in Bengaluru", '
        '"Show my cart" or "Preview order". Use your profile for allergies and delivery details.')
ERRORS = {
    "address_required": "Add a delivery address in Manage profile, then preview again.",
    "cart_empty": "Your cart is empty. Find a dish first.",
    "restaurant_closed": "That restaurant is closed. Try another open restaurant.",
    "mixed_restaurants": "Your cart is for another restaurant. Remove those items before switching.",
    "budget_exceeded": "This exceeds your budget. Reduce the quantity in your cart.",
    "quantity_limit": "Choose at most 99 of each dish.",
    "unsafe": "Check your diet and allergens. Remove incompatible items before checkout.",
    "confirmation": "The preview expired or changed. Ask for a new preview.",
    "acknowledgement": "That warning is no longer valid. Preview your order again.",
    "order_not_found": "I couldn't find that order in your account.",
    "cancel": "Only placed or accepted orders can be cancelled.",
}
ORDINALS = ["first", "second", "third", "fourth", "fifth"]
CITIES = ("bengaluru", "hyderabad", "delhi", "pune", "mumbai", "chennai")
CUISINES = ("south indian", "north indian", "street food", "chinese", "seafood", "healthy", "desserts")


class Guidance(Exception):
    """Safe, user-facing recovery instructions."""


def cart_text(cart):
    if not cart["items"]:
        return "Your cart is empty."
    rows = [f"{i['quantity']} x {i['dish_name']} - INR {i['line_total']}" for i in cart["items"]]
    rows.append(f"Total INR {cart['total']}")
    rows.append('Say "Preview order" to review.' if cart["is_valid"] else "Remove incompatible items before checkout.")
    return "\n".join(rows)


class DemoAssistant(GenieAgent):
    def __init__(self):
        # One instance per request. Inherit only the authenticated in-process MCP client.
        self.http_transport = None
        self.traces = []
        self.preview = None
        self.view = {"picks": []}

    async def call(self, name, **args):
        trace = {"type": "tool_started", "tool": name, "status": "error"}
        self.traces.append(trace)
        try:
            result = await self._mcp(self.token, name, args)
        except Exception as exc:
            raise Guidance("The local simulator didn't respond. Check your cart and order status before retrying.") from exc
        if result.isError or not result.structuredContent:
            error = " ".join(getattr(part, "text", "") for part in result.content)
            raise Guidance(next((msg for code, msg in ERRORS.items() if code in error),
                                "I couldn't complete that action. Check your selection and cart."))
        trace["status"] = "complete"
        return result.structuredContent

    async def respond(self, db, user, conversation, text, token):
        self.token = token
        self.profile = user.profile
        history = list(conversation.history or [])
        self.state = dict(history[-1].get("demo", {})) if history else {}
        self.budget = budget_limit(text, self.profile.default_budget)
        if self.state.get("budget") is not None:
            self.budget = min(self.budget, self.state["budget"]) if self.budget is not None else self.state["budget"]
        self.state["budget"] = self.budget
        try:
            reply = await self.handle(text, conversation)
        except Guidance as exc:
            self.view = {"picks": []}
            reply = str(exc)
        history.append({"role": "user", "parts": [{"text": text}]})
        preview = self.preview or {}
        conversation.pending_confirmation = preview.get("confirmation_id")
        conversation.pending_high_value_acknowledgement = preview.get("acknowledgement_id")
        if preview:
            history.append({"role": "user", "parts": [{"functionResponse": {
                "name": "preview_order", "response": preview}}]})
        # Only expose display data. Internal selections and preview credentials stay server-side.
        self.view["order_id"] = self.state.get("order")
        history.append({"role": "model", "parts": [{"text": reply}], "demo": self.state,
                        "demo_view": self.view})
        conversation.history = history[-80:]
        db.commit()
        return {"conversation_id": conversation.id, "response": reply, "traces": self.traces, "demo": self.view}

    def check_budget(self, total):
        if self.budget is not None and total > self.budget:
            raise Guidance(ERRORS["budget_exceeded"])

    async def handle(self, text, conversation):
        q = " ".join(text.lower().rstrip(".!?").split())
        auth = _checkout_authorization(conversation, text)
        if clearly_confirms(text):
            if auth != "place_order":
                return 'Please say "Preview order" and review the current cart before confirming.'
            order = await self.call("place_order", confirmation_id=conversation.pending_confirmation)
            self.state["order"] = order["id"]
            return f'Simulated order {order["id"]} placed. Say "Track my order" or "Cancel my order".'
        ack = clearly_acknowledges_high_value(text)
        if ack or re.fullmatch(r"(?:preview|review|check)(?: my| the)? (?:order|cart)|checkout|preview", q):
            if ack and auth != "acknowledge":
                return "Preview your order first and review the high-value warning."
            self.check_budget((await self.call("view_cart"))["total"])
            args = {"high_value_acknowledgement_id": conversation.pending_high_value_acknowledgement} if ack else {}
            preview = await self.call("preview_order", **args)
            self.check_budget(preview["total"])
            self.preview = preview
            return _preview_reply(preview)
        cancel = explicitly_requests_cancel(text)
        if cancel or re.fullmatch(r"(?:track|show|where is)(?: my| the)?(?: last)? order|order status", q):
            if not self.state.get("order"):
                return "I have no order in this conversation. Open the chat where you placed it."
            order = await self.call("cancel_order" if cancel else "track_order", order_id=self.state["order"])
            return f"Simulated order {order['id']} - {order['status'].replace('_', ' ')}"
        if re.search(r"\bcart\b", q) and not re.search(r"\b(add|put|remove|delete|change)\b", q):
            return cart_text(await self.call("view_cart"))
        if re.search(r"\b(allerg\w*|without|avoid|free)\b", q):
            return "Set exclusions in Manage profile before searching. Allergen listings are not medical guarantees."
        if explicitly_requests_cart_change(text, has_cart_context=True):
            return await self.add(q)
        if "menu" in q:
            if "jain" in q:
                self.state.update(veg=True, jain=True)
            elif re.search(r"\bveg(etarian)?\b", q):
                self.state["veg"] = True
            return await self.menu(q)
        if re.search(r"\b(find|show|search|suggest|recommend|nearby|food|restaurants?|dishes|vegetarian|jain|dosa|biryani)\b", q):
            return await self.search(q)
        return HELP + ' After a preview, say "I acknowledge the warning" if requested, then "Confirm order" after final review.'

    def eligible(self, menu):
        allergens = [a.allergen for a in self.profile.allergens]
        dishes = safe_menu(menu, allergens, self.profile.diet)["dishes"]
        return [d for d in dishes if (self.budget is None or d["price"] <= self.budget)
                and (not self.state.get("veg") or d["veg_type"] == "veg")
                and (not self.state.get("jain") or d["jain_friendly"])]

    async def search(self, q):
        city = next((c.title() for c in CITIES if re.search(rf"\b{c}\b", q)), self.profile.city)
        q = re.sub(r"\bdessert\b", "desserts", q)
        cuisine = next((c for c in CUISINES if c in q), None)
        jain = "jain" in q or self.profile.diet == "jain"
        veg = jain or self.profile.diet == "veg" or bool(re.search(r"\bveg(etarian)?\b", q))
        self.state.update(jain=jain, veg=veg, restaurants=[], dishes=[])
        query = re.split(r"\b(?:under|below|within|budget|up to|max|less than)\b", q)[0]
        words = set(re.findall(r"[a-z]+", query)) - set(CITIES) - set((cuisine or "").split())
        words -= set("please find show me some something search for nearby near in around from a the good best "
                     "recommend suggest food restaurants restaurant dishes dish options meal vegetarian veg jain friendly "
                     "my preferences i want to eat today based on category by dinner lunch breakfast".split())
        if words == {"biryani"} and "restaurant" in q:
            cuisine, words = "biryani", set()
        result = await self.call("search_restaurants", city=city, cuisine=cuisine, is_open=True,
                                 vegetarian=veg or None, jain_friendly=jain or None,
                                 max_price=max(0, self.budget) if self.budget is not None else None)
        rows = []
        for r in result["restaurants"]:
            menu = await self.call("get_menu", restaurant_id=r["id"])
            matches = [d for d in self.eligible(menu) if all(w.rstrip("s") in d["name"].lower() for w in words)]
            if matches and menu["restaurant"]["is_open"]:
                self.state["restaurants"].append([r["id"], r["name"]])
                dish = max(matches, key=lambda d: d["rating"])
                rows.append(self.option(dish, r))
            if len(rows) == 5:
                break
        if not rows:
            return f"No matching open options in {city}. Try another dish or cuisine."
        diet = "Jain-friendly" if jain else "Vegetarian" if veg else "Recommended"
        self.view.update(heading=f"{diet} {cuisine.title() + ' ' if cuisine else ''}picks in {city}", search=True)
        return f"{diet} picks in {city}\n" + "\n".join(rows) + '\nSay "Menu 1" or "Add option 1".'

    def option(self, dish, restaurant):
        self.view["picks"].append({
            **dish_details(dish),
            "dish_id": dish["id"], "name": dish["name"], "price": dish["price"],
            "restaurant_id": restaurant["id"], "restaurant": restaurant["name"],
            "cuisine": restaurant["cuisine"], "rating": restaurant["rating"], "is_open": restaurant["is_open"],
        })
        self.state["dishes"].append([dish["id"], dish["name"], restaurant["id"]])
        return (f"{len(self.state['dishes'])}. {dish['name']} ({dish['id']}) - INR {dish['price']} "
                f"at {restaurant['name']} ({restaurant['id']}, {restaurant['cuisine']})")

    async def menu(self, q):
        restaurants = self.state.get("restaurants", [])
        match = re.search(r"\br\d{3}\b", q)
        number = re.search(r"\b(\d+)\b", q)
        index = int(number[1]) if number else next((i for i, w in enumerate(ORDINALS, 1) if w in q), 0)
        rid = match[0].upper() if match else None
        named = [r for r, name in restaurants if q.endswith(name.lower())]
        if not rid and len(named) == 1:
            rid = named[0]
        if not rid and 0 < index <= len(restaurants):
            rid = restaurants[index-1][0]
        if not rid and len(restaurants) == 1 and q in {"menu", "show menu", "show me the menu"}:
            rid = restaurants[0][0]
        if not rid:
            return 'Which restaurant? Use "Menu 1" after a search or "Menu R001".'
        menu = await self.call("get_menu", restaurant_id=rid)
        self.state["dishes"] = []
        if not menu["restaurant"]["is_open"]:
            return ERRORS["restaurant_closed"]
        self.view["heading"] = menu["restaurant"]["name"] + " menu"
        dishes = self.eligible(menu)
        rows = [self.option(d, menu["restaurant"]) for d in dishes]
        return "\n".join(rows) + '\nSay "Add option 1" or "Add 2 option 1".' if rows else "No matching dishes."

    async def add(self, q):
        match = re.fullmatch(r"(?:please )?(?:add|put|order) (?:(\d{1,2}|one|two|three) )?(.+?)(?: to (?:my )?cart)?", q)
        if not match:
            return 'Choose a listed dish, for example "Add option 1".'
        count, target = match.groups()
        quantity = int({"one": "1", "two": "2", "three": "3"}.get(count, count or "1"))
        choices = self.state.get("dishes", [])
        option = re.fullmatch(r"(?:option|dish) (\d+)", target)
        ordinal = re.fullmatch(r"(?:the )?(first|second|third|fourth|fifth) (?:one|dish|option)", target)
        if ordinal:
            i = ORDINALS.index(ordinal[1])
            choices = choices[i:i+1]
        elif option:
            i = int(option[1])
            choices = choices[i-1:i] if i else []
        else:
            choices = [row for row in choices if target in (row[0].lower(), row[1].lower())]
        if len(choices) != 1 or not quantity:
            return 'Please pick one dish from the latest results by ID or option number and specify a positive quantity.'
        did, _, rid = choices[0]
        menu = await self.call("get_menu", restaurant_id=rid)
        if not menu["restaurant"]["is_open"]:
            return ERRORS["restaurant_closed"]
        dish = next((d for d in self.eligible(menu) if d["id"] == did), None)
        if not dish:
            return "That dish no longer fits your diet, allergens or budget. Refresh the menu."
        cart = await self.call("view_cart")
        self.check_budget(cart["total"] + quantity * dish["price"])
        updated = await self.call("add_to_cart", dish_id=did, quantity=quantity, mode="add")
        return "Added to cart.\n" + cart_text(updated)
