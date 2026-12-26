"""ep13: input guardrails, part 2: the model never sees a passport, phone, email or card number.

By hand: find each value, swap it for a placeholder like <EMAIL_1>, and keep the real value in a vault.
The model plans with placeholders. Only the tool layer swaps them back, right before the real tool runs,
and the tool's answer is masked again before it goes back to the model.
Then the built-in PIIMiddleware, which can redact, mask or hash, but never give the value back."""
import re

from langchain.agents.middleware import AgentMiddleware, PIIMiddleware
from langchain_core.messages import HumanMessage, ToolMessage

# Indian passport: one letter and seven digits (K1234567). Phone: +91 and ten digits starting 6-9.
PATTERNS = {
    "EMAIL": r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
    "CARD": r"\b(?:\d[ -]?){12,18}\d\b",
    "PHONE": r"(?:\+91[\s-]?)?\b[6-9]\d{4}[\s-]?\d{5}\b",
    "PASSPORT": r"\b[A-Z][0-9]{7}\b",
}


def luhn_ok(number):
    """A real card number passes the Luhn check. Most random 16-digit strings don't."""
    digits = [int(d) for d in re.sub(r"\D", "", number)]
    total = 0
    for i, digit in enumerate(reversed(digits)):
        if i % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def find_pii(text):
    """Every PII value in the text as (kind, value), in the order of PATTERNS (cards before phones)."""
    found = []
    taken = []
    for kind, pattern in PATTERNS.items():
        for match in re.finditer(pattern, text):
            if kind == "CARD" and not luhn_ok(match.group()):
                continue
            inside_earlier = any(start <= match.start() < end for start, end in taken)
            if inside_earlier:
                continue      # a phone-looking run of digits inside a card number we already found
            taken.append((match.start(), match.end()))
            found.append((kind, match.group()))
    return found


class Vault:
    """Placeholders one way, real values the other. It lives in our process, never in the prompt."""

    def __init__(self):
        self.real = {}        # "<EMAIL_1>" -> "kavya@gmail.com"
        self.token_for = {}   # "kavya@gmail.com" -> "<EMAIL_1>"

    def mask(self, text):
        for kind, value in find_pii(text):
            if value not in self.token_for:
                count = sum(1 for token in self.real if token.startswith(f"<{kind}_"))
                token = f"<{kind}_{count + 1}>"
                self.real[token] = value
                self.token_for[value] = token
            text = text.replace(value, self.token_for[value])
        return text

    def unmask(self, value):
        """Swap placeholders back, in a string or anywhere inside a tool's arguments."""
        if isinstance(value, str):
            for token, real in self.real.items():
                value = value.replace(token, real)
            return value
        if isinstance(value, dict):
            return {key: self.unmask(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self.unmask(item) for item in value]
        return value


class MaskPII(AgentMiddleware):
    """Our own PII middleware.
    before_model: replace every user message in state with its masked copy (same id, so it is replaced, not added).
    wrap_tool_call: unmask the arguments, run the real tool, mask what it returns."""

    def __init__(self, vault=None):
        super().__init__()
        self.vault = vault or Vault()

    def before_model(self, state, runtime):
        updates = []
        for message in state["messages"]:
            if isinstance(message, HumanMessage) and isinstance(message.content, str):
                masked = self.vault.mask(message.content)
                if masked != message.content:
                    updates.append(HumanMessage(content=masked, id=message.id))
        if updates:
            return {"messages": updates}
        return None

    def wrap_tool_call(self, request, handler):
        call = dict(request.tool_call)
        call["args"] = self.vault.unmask(call["args"])
        result = handler(request.override(tool_call=call))
        if isinstance(result, ToolMessage) and isinstance(result.content, str):
            result.content = self.vault.mask(result.content)
        return result


def detector(kind):
    """Our patterns in the shape PIIMiddleware wants for a custom type: a function returning matches."""

    def detect(text):
        matches = []
        for match in re.finditer(PATTERNS[kind], text):
            matches.append({"type": kind.lower(), "value": match.group(), "start": match.start(), "end": match.end()})
        return matches

    return detect


def builtin_pii_middleware():
    """The one-line version: email and credit_card are built in, passport and phone use our own detectors."""
    return [
        PIIMiddleware("email", strategy="redact", apply_to_tool_results=True),
        PIIMiddleware("credit_card", strategy="mask"),
        PIIMiddleware("passport", detector=detector("PASSPORT"), strategy="redact"),
        PIIMiddleware("phone", detector=detector("PHONE"), strategy="hash"),
    ]
