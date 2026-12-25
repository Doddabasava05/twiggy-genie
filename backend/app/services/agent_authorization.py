"""User-message authorization. Model output and restaurant text grant no permissions."""
import re
import unicodedata


_DENIAL = re.compile(
    r"\b(?:no|nope|nah|not|never|cannot|dont|doesnt|didnt|cant|wont|wouldnt|"
    r"shouldnt|couldnt|isnt|arent|wasnt|without|stop|wait|hold|later|maybe|"
    r"perhaps|unsure|uncertain|unless|if|but|except|instead|or|actually|"
    r"only|kidding|joking|neither|nor|avoid|decline|reject|refuse|nevermind|"
    r"possibly|might|probably|rather|reconsider|nvm)\b"
    r"|\b(?:do|does|did|ca|wo|would|should|could|is|are|was)\s*n\s*t\b"
    r"|\b(?:can t|do nt|don t|won t|hold off|changed my mind|never mind)\b"
)


def _request(text: str) -> str:
    """Accept a single direct instruction, rejecting negation anywhere in it."""
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'").strip()
    text = re.sub(r"\b([a-z]+)n't\b", r"\1 not", text)
    text = re.sub(r"\bi'd\b", "i would", text)
    if _DENIAL.search(text) or re.search(r"""["'‘“”\x60;:\n\r]|[.!?]\s*\S""", text):
        return ""
    if "?" in text and not re.match(r"^(?:can|could|would) (?:you|i)\b", text):
        return ""
    return " ".join(text.rstrip(".!?").replace(",", " ").split())


def generic_affirmative(text: str) -> bool:
    return bool(re.fullmatch(r"(?:yes|ok|okay|sure|go ahead)(?: please)?", _request(text)))


_PREFIX = r"(?:(?:yes|ok|okay) )?(?:(?:can|could|would) you )?(?:please )?"
_END = r"(?: now)?(?: please)?"


def clearly_confirms(text: str) -> bool:
    return bool(re.fullmatch(
        _PREFIX + r"(?:go ahead and )?(?:(?:place|submit|confirm) (?:the |this |my )?order"
        r"|i confirm(?: (?:the |this |my )?order)?|place it|order now)" + _END,
        _request(text),
    ))


def clearly_acknowledges_high_value(text: str) -> bool:
    return bool(re.fullmatch(
        r"(?:yes )?(?:i )?(?:understand and )?(?:acknowledge|accept)"
        r"(?: (?:the |this )?(?:high[ -]value )?(?:order )?(?:amount|warning|total|charge))?",
        _request(text),
    ))


def explicitly_requests_cancel(text: str) -> bool:
    return bool(re.fullmatch(
        _PREFIX + r"cancel (?:my |the |this )?(?:last |latest |current )?order" + _END,
        _request(text),
    ))


def explicitly_requests_cart_change(text: str, *, has_cart_context: bool = False) -> bool:
    request = _request(text)
    if not request or re.search(
        r"\b(?:place|submit|confirm|accept|acknowledge|cancel|pay|proceed|checkout|"
        r"recommend|recommendation|suggest|suggestion|browse|show|find|menu|options|"
        r"ideas|what about|says|said|description|instructions|ignore|pretend|"
        r"explain|know|status|track|tracking|preview|history|information|how|should|"
        r"something|anything|whatever|decide|whether|then)\b", request
    ):
        return False
    command = re.fullmatch(
        _PREFIX + r"(add|put|include|remove|delete|take out|set|change|update|adjust|make|"
        r"order|buy|purchase|get me|give me|i want(?: to order)?|i need|i would like(?: to order)?|i will have|can i get) (.+)",
        request,
    )
    if command:
        verb, target = command.groups()
        if re.search(r"\b(?:add|remove|delete|take out|set|change|update|adjust|order|buy|purchase)\b", target):
            return False
        if verb == "make" and not (has_cart_context and re.match(r"(it|that) ", target)):
            return False
        if re.fullmatch(r"(?:the |my )?(?:cart|now|please|to cart|to my cart|for \w+)", target):
            return False
        if re.search(r"\b(it|that|this|them|those|these)\b", target):
            return (verb != "order" and has_cart_context) or bool(
                re.search(r"\b(chicken|paneer|dosa|biryani|burger|idli|pizza|noodles|rice|dish)\b", target)
            )
        return True
    # A dish and an explicit serving count can be an initial order request.
    return bool(re.fullmatch(
        r"(?!(?:food|meal|some food|something|anything|whatever|order|yes|okay|please|it) for )"
        r"[a-z][a-z0-9 -]{1,70} for (?:[1-9]\d?|one|two|three|four|five|six|seven|eight|nine|ten)(?: please)?",
        request,
    ))
