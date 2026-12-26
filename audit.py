"""ep16: an append-only audit log of every tool call: who, which agent, which tool, what arguments, what happened.

Each line is JSON and carries the hash of the line before it (a hash chain). Change, delete or reorder one old
line and verify() finds the break. PII and secrets are masked before anything is written."""
import hashlib
import json
import os
import re
import time
from pathlib import Path

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage

import pii

GENESIS = "0" * 64
SECRET_PATTERNS = [r"sk-or-v1-[0-9a-f]{20,}", r"sk-[A-Za-z0-9_-]{20,}", r"RF-OVERRIDE-\d+"]


def secret_values():
    """Every value in our .env-style settings that looks like a key: it must never reach a prompt or a log."""
    values = []
    for name, value in os.environ.items():
        if any(word in name for word in ("KEY", "TOKEN", "SECRET", "PASSWORD")) and len(value) >= 12:
            values.append(value)
    return values


def scrub(text):
    """Mask PII (ep13's patterns) and secrets in a string."""
    for value in secret_values():
        text = text.replace(value, "[SECRET]")
    for pattern in SECRET_PATTERNS:
        text = re.sub(pattern, "[SECRET]", text)
    for kind, value in pii.find_pii(text):
        text = text.replace(value, f"[{kind}]")
    return text


class AuditLog:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def last_hash(self):
        if not self.path.exists():
            return GENESIS
        lines = self.path.read_text().splitlines()
        if not lines:
            return GENESIS
        return json.loads(lines[-1])["hash"]

    def write(self, **entry):
        entry = {"ts": time.time(), **entry, "prev": self.last_hash()}
        body = scrub(json.dumps(entry, sort_keys=True, ensure_ascii=False))
        entry = json.loads(body)
        entry["hash"] = hashlib.sha256(body.encode()).hexdigest()
        with open(self.path, "a") as file:      # "a": we only ever add to the end
            file.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")
        return entry

    def entries(self):
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines() if line]

    def verify(self):
        """Walk the chain. Returns (True, n) or (False, the line number where it breaks)."""
        previous = GENESIS
        for number, entry in enumerate(self.entries(), start=1):
            stated = entry.pop("hash")
            body = json.dumps(entry, sort_keys=True, ensure_ascii=False)
            if entry["prev"] != previous or hashlib.sha256(body.encode()).hexdigest() != stated:
                return False, number
            previous = stated
        return True, len(self.entries())


class AuditMiddleware(AgentMiddleware):
    """Around every tool call: run it, then write one line. Denied and failed calls are logged too."""

    def __init__(self, log, agent_name):
        super().__init__()
        self.log = log
        self.agent_name = agent_name

    def wrap_tool_call(self, request, handler):
        context = getattr(request.runtime, "context", None)
        traveller = getattr(context, "traveller_id", None)
        result = handler(request)
        content = getattr(result, "content", "")
        outcome = "ok"
        if isinstance(result, ToolMessage) and (result.status == "error" or '"error"' in str(content)
                                                or "'error'" in str(content)):
            outcome = "refused"
        self.log.write(agent=self.agent_name, traveller=traveller, tool=request.tool_call["name"],
                       args=request.tool_call["args"], outcome=outcome, result=str(content)[:200])
        return result
