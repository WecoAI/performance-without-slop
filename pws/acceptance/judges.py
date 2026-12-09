"""The two judges of the acceptance predictor: Claude Sonnet 5.5 (Anthropic API) and Gemini 4 Neon (Gemini API,
thinking level high), each asked once per change with the same input and system prompt, no tools.

A reply must be one JSON object with every score a whole number from 1 to 5 and an exact quote from the material as
evidence for each item. A reply that breaks a rule is answered once with the reasons, and the judge replies again
(the re-ask). A reply is usable when its scores are valid; a quote that is not exact does not make it unusable.
Passing errors of the provider (timeouts, rate limits, overload, a reply with no text) are retried after 30 s,
2 min and 5 min. Any other error (a bad key, no credit, an unknown model) is a refusal: it is not retried and it
stops the batch (run.py). Redirects are not followed, so a key is only ever sent to the configured address, and no
error text keeps a key.

Keys: ANTHROPIC_API_KEY and GEMINI_API_KEY. Endpoints can be moved with PWS_ANTHROPIC_BASE and
PWS_GEMINI_BASE (for a proxy that speaks the same API).
"""
from __future__ import annotations

import http.client
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

SYSTEM = "You are a careful, independent reviewer. Follow the user's instructions exactly."
JUDGES = {"sonnet": "claude-sonnet-5-5", "neon": "gemini-4-neon"}
ITEMS = ["V1", "V2", "V3", "V4", "V5", "C1", "C2", "C3", "C4", "C5"]
SCORES = ITEMS + ["V", "C"]
MIN_CHARS = 8
TIMEOUT = {"sonnet": 600, "neon": 900}
WAITS = (30, 120, 300)
REASK = ("\n\nYour previous reply was rejected for these reasons:\n{reasons}\n\nYour previous reply was:\n{reply}\n\n"
         "Reply again with the corrected single JSON object only, following every rule above. Each evidence "
         "\"quote\" must be copied character for character from the material.\n")


# ---- replies
def parse(text: Optional[str]) -> Tuple[Optional[Dict[str, Any]], str]:
    t = (text or "").strip()
    if not t:
        return None, "empty"
    mode = "clean"
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
        mode = "fenced"
    try:
        d = json.loads(t)
        return (d, mode) if isinstance(d, dict) else (None, "not_object")
    except ValueError:
        pass
    a, b = t.find("{"), t.rfind("}")
    if a >= 0 and b > a:
        try:
            d = json.loads(t[a:b + 1])
            return (d, "extracted") if isinstance(d, dict) else (None, "not_object")
        except ValueError:
            pass
    return None, "unparseable"


def words(s: Optional[str]) -> str:
    return " " + " ".join(re.findall(r"\w+", (s or "").lower())) + " "


def material_of(prompt: str) -> str:
    """The part of a judge input that is pull request material (after the rubric and instructions)."""
    return prompt.split("# Pull request material", 1)[-1]


def quote_found(quote: str, material_words: str) -> str:
    """Case-insensitive on runs of word characters; "..." splits a quote into pieces that must each be found."""
    pieces = [words(p) for p in re.split(r"\.\.\.|…|\[\.\.\.\]", quote or "")]
    pieces = [p for p in pieces if len(p.replace(" ", "")) >= MIN_CHARS]
    if not pieces:
        return "too_short"
    return "found" if all(p in material_words for p in pieces) else "not_found"


def validate(d: Any, material_words: str) -> List[str]:
    v: List[str] = []
    if not isinstance(d, dict):
        return ["output is not a JSON object"]
    for k in SCORES:
        x = d.get(k)
        if isinstance(x, bool) or not isinstance(x, (int, float)):
            v.append(f"{k} is not a number ({x!r})")
        elif not float(x).is_integer() or not 1 <= x <= 5:
            v.append(f"{k} must be a whole number from 1 to 5 (got {x!r})")
    if d.get("decision") not in ("merge", "close", "ignore"):
        v.append(f"decision must be merge, close or ignore (got {d.get('decision')!r})")
    p = d.get("p_merge")
    if isinstance(p, bool) or not isinstance(p, (int, float)) or not 0 <= p <= 1:
        v.append(f"p_merge must be a number from 0 to 1 (got {p!r})")
    ev = d.get("evidence")
    if not isinstance(ev, dict):
        v.append("evidence must be an object with one entry per item")
    else:
        for k in ITEMS:
            e = ev.get(k)
            q = e.get("quote") if isinstance(e, dict) else None
            if not isinstance(q, str) or not q.strip():
                v.append(f"evidence.{k} needs a \"quote\" string")
                continue
            r = quote_found(q, material_words)
            if r == "too_short":
                v.append(f"evidence.{k}.quote is too short to check (at least {MIN_CHARS} letters or digits): {q[:80]!r}")
            elif r == "not_found":
                v.append(f"evidence.{k}.quote is not an exact quote from the material: {q[:160]!r}")
    for k in ("for", "against"):
        if not isinstance(d.get(k), str) or not d.get(k).strip():
            v.append(f"\"{k}\" must be one sentence")
    a = d.get("ai_origin_effect")
    if not isinstance(a, dict) or a.get("effect") not in ("none", "against", "for") or not isinstance(a.get("why"), str):
        v.append("ai_origin_effect must be {\"effect\": \"none\"|\"against\"|\"for\", \"why\": \"one sentence\"}")
    return v


def usable(violations: List[str]) -> bool:
    """Valid scores: every violation, if any, is about an evidence quote."""
    return not [v for v in violations if not v.startswith("evidence.")]


# ---- providers
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # the redirect comes back as an HTTPError: the key headers never go to another address


_OPENER = urllib.request.build_opener(_NoRedirect)
TRANSIENT = re.compile(r"^HTTP (408|409|425|429|5\d\d)\b")


def retryable(err: Optional[str]) -> bool:
    """An HTTP error is retried only when it can pass (timeout, rate limit, overload, a server error); a transport
    failure, a reply that is not JSON and a reply with no text are retried; a request that could not be sent is not."""
    e = str(err or "")
    if e.startswith("HTTP "):
        return bool(TRANSIENT.match(e))
    return not e.startswith("request not sent")


def _redact(text: str, headers: Dict[str, str]) -> str:
    """Error text never carries a header value (the keys): whole, stripped or one line of it. Call it before cutting
    the text, so that no cut leaves part of a key."""
    for v in headers.values():
        forms = {v, v.strip(), *v.split()}
        for x in sorted(forms, key=len, reverse=True):
            if len(x) >= 8:
                text = text.replace(x, "[redacted]")
    return text


def _post(url: str, body: Dict[str, Any], headers: Dict[str, str], timeout: int) -> Tuple[Optional[Dict], Optional[str]]:
    def not_sent(e: Exception) -> Tuple[None, str]:
        # The request itself is bad: no retry can pass. The exception's text is left out: Python quotes the bad
        # header value in it, escaped in ways no redaction can list.
        return None, (f"request not sent: {type(e).__name__}: check that the key has no line break and that the "
                      "endpoint variable is a full http(s) address")

    try:
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers=dict(headers, **{"Content-Type": "application/json"}))
        with _OPENER.open(req, timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        if 300 <= e.code < 400:  # the address it points to is not printed: a proxy can put credentials in it
            return None, f"HTTP {e.code}: redirect not followed; set the endpoint variable to the final address"
        try:  # the body can fail to arrive; the status still decides
            raw = e.read(4001)  # a body cut by this read could end inside a key: it is not shown
            detail = "(body too long to show)" if len(raw) > 4000 else _redact(raw.decode("utf-8", "replace"), headers)[:400]
        except (OSError, http.client.HTTPException, ValueError) as x:
            detail = f"(body not read: {type(x).__name__})"
        return None, f"HTTP {e.code}: {detail}"
    except http.client.InvalidURL as e:  # a bad port in the endpoint variable
        return not_sent(e)
    except urllib.error.URLError as e:
        if "unknown url type" in str(e):  # a bad scheme in the endpoint variable
            return not_sent(e)
        return None, f"{type(e).__name__}: {_redact(str(e), headers)[:300]}"
    except (TimeoutError, OSError, http.client.HTTPException) as e:
        return None, f"{type(e).__name__}: {_redact(str(e), headers)[:300]}"
    except ValueError as e:  # no scheme in the endpoint variable, or a header value with a line break
        return not_sent(e)
    try:
        return json.loads(raw.decode("utf-8")), None
    except ValueError as e:
        return None, f"reply is not JSON: {str(e)[:200]}"


def _key(name: str) -> str:
    k = (os.environ.get(name) or "").strip()  # a CRLF .env leaves a \r at the end
    if not k:
        raise SystemExit(f"{name} is not set: the acceptance predictor's judges need it")
    return k


def call_sonnet(text: str) -> Tuple[Optional[str], Dict[str, Any]]:
    base = os.environ.get("PWS_ANTHROPIC_BASE", "https://api.anthropic.com").rstrip("/")
    body = {"model": JUDGES["sonnet"], "max_tokens": 32000, "system": SYSTEM,
            "messages": [{"role": "user", "content": text}]}
    d, err = _post(f"{base}/v1/messages", body, {"x-api-key": _key("ANTHROPIC_API_KEY"),
                                                 "anthropic-version": "2023-06-01"}, TIMEOUT["sonnet"])
    if d is None:
        return None, {"error": err}
    u = d.get("usage") or {}
    meta = {"model": d.get("model"), "stop": d.get("stop_reason"), "input_tokens": u.get("input_tokens", 0),
            "output_tokens": u.get("output_tokens", 0)}
    reply = "".join(b.get("text", "") for b in d.get("content") or [] if b.get("type") == "text")
    if not reply:
        return None, dict(meta, error=f"no text (stop {d.get('stop_reason')})")
    return reply, meta


def call_neon(text: str) -> Tuple[Optional[str], Dict[str, Any]]:
    base = os.environ.get("PWS_GEMINI_BASE", "https://generativelanguage.googleapis.com").rstrip("/")
    body = {"systemInstruction": {"parts": [{"text": SYSTEM}]},
            "contents": [{"role": "user", "parts": [{"text": text}]}],
            "generationConfig": {"thinkingConfig": {"thinkingLevel": "high"}}}
    d, err = _post(f"{base}/v1beta/models/{JUDGES['neon']}:generateContent", body,
                   {"x-goog-api-key": _key("GEMINI_API_KEY")}, TIMEOUT["neon"])
    if d is None:
        return None, {"error": err}
    cand = (d.get("candidates") or [{}])[0]
    parts = (cand.get("content") or {}).get("parts") or []
    u = d.get("usageMetadata") or {}
    meta = {"model": d.get("modelVersion"), "stop": cand.get("finishReason"),
            "input_tokens": u.get("promptTokenCount", 0),
            "output_tokens": u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0)}
    reply = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not reply:
        return None, dict(meta, error=f"no text (finish {cand.get('finishReason')}, "
                                      f"block {(d.get('promptFeedback') or {}).get('blockReason')})")
    return reply, meta


CALLS: Dict[str, Callable[[str], Tuple[Optional[str], Dict[str, Any]]]] = {"sonnet": call_sonnet, "neon": call_neon}


STOPPED = "stopped: another request was refused"


def ask(judge: str, text: str, sleep: Callable[[float], Any] = time.sleep,
        stop: Optional[threading.Event] = None) -> Tuple[Optional[str], Dict[str, Any]]:
    """One call, with the provider-error retries. The token counts add up every provider attempt (a reply with no
    text can still have used paid tokens). A refusal sets `stop` at once; a set `stop` ends the call before its next
    attempt (run.py passes `stop.wait` as `sleep`, so a wait ends too)."""
    meta: Dict[str, Any] = {}
    used = {"input_tokens": 0, "output_tokens": 0}
    for attempt in range(len(WAITS) + 1):
        if stop is not None and stop.is_set():
            return None, dict(meta, error=STOPPED, **used)
        t0 = time.time()
        reply, meta = CALLS[judge](text)
        for k in used:
            used[k] += meta.get(k) or 0
        meta = dict(meta, seconds=round(time.time() - t0, 1), provider_attempts=attempt + 1, **used)
        if reply is not None:
            return reply, meta
        if not retryable(meta.get("error")):
            # refused (a bad key, no credit, an unknown model, a request that cannot be sent): every run would get
            # the same answer, so the batch stops
            meta["refused"] = True
            if stop is not None:
                stop.set()
            break
        if attempt < len(WAITS):
            sleep(WAITS[attempt])
    return None, meta


def judge(name: str, text: str, sleep: Callable[[float], Any] = time.sleep,
          stop: Optional[threading.Event] = None) -> Dict[str, Any]:
    """Asks one judge, with one re-ask on a reply that breaks a rule. Returns the record of the judgment: the final
    parsed reply, its violations, whether it is usable, the attempts and their token counts."""
    mwords = words(material_of(text))
    rec: Dict[str, Any] = {"judge": name, "model": JUDGES[name], "attempts": []}
    prompt = text
    for _ in range(2):
        reply, meta = ask(name, prompt, sleep, stop)
        d, mode = parse(reply) if reply is not None else (None, "no reply")
        viol = validate(d, mwords) if d is not None else [f"reply could not be parsed as one JSON object ({mode})"]
        rec["attempts"].append({"meta": meta, "parse_mode": mode, "violations": viol, "reply": reply})
        if not viol or reply is None:
            break
        prompt = text + REASK.format(reasons="\n".join("- " + x for x in viol[:20]), reply=(reply or "")[:8000])
    parsed = [a for a in rec["attempts"] if a["parse_mode"] in ("clean", "fenced", "extracted")]
    # the last usable reply: a re-ask that comes back worse does not throw away valid scores
    good = [a for a in parsed if usable(a["violations"])]
    pick = good[-1] if good else (parsed[-1] if parsed else None)
    final = parse(pick["reply"])[0] if pick else None
    viol = pick["violations"] if pick else ["no parsed reply"]
    rec.update(final=final, violations=viol, usable=final is not None and usable(viol),
               scores={k: final[k] for k in SCORES} if final is not None and usable(viol) else None,
               input_tokens=sum(a["meta"].get("input_tokens", 0) for a in rec["attempts"]),
               output_tokens=sum(a["meta"].get("output_tokens", 0) for a in rec["attempts"]),
               error=None if parsed else rec["attempts"][-1]["meta"].get("error"),
               refused=any(a["meta"].get("refused") for a in rec["attempts"]))
    return rec
