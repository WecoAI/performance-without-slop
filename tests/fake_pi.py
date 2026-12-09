"""A stand-in for `pi --mode rpc` in the goal-mode tests: it speaks the RPC records the harness reads (response,
message_update, message_end, tool_execution_start, agent_settled) and calls the three tool endpoints the way the
goal_tools.ts extension does. FAKE_PI_PLAN picks what the "agent" does; FAKE_PI_LOG receives what it saw."""
import json
import os
import sys
import time
import urllib.request

PLAN = os.environ.get("FAKE_PI_PLAN", "improve")
PORT, TOKEN = os.environ["PWS_GOAL_PORT"], os.environ["PWS_GOAL_TOKEN"]
seen = {"argv": sys.argv[1:], "prompts": [], "tools": [], "key": os.environ.get("PWS_PI_API_KEY"),
        "models": json.load(open(os.path.join(os.environ["PI_CODING_AGENT_DIR"], "models.json")))}


def save():
    with open(os.environ["FAKE_PI_LOG"], "w") as f:
        json.dump(seen, f)


def emit(**record):
    sys.stdout.write(json.dumps(record) + "\n")
    sys.stdout.flush()


def tool(name, token=TOKEN, **body):
    emit(type="tool_execution_start", toolCallId=f"call-{len(seen['tools'])}", toolName=name, args=body)
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/{name}", data=json.dumps(body).encode(), method="POST",
                                 headers={"content-type": "application/json", "x-goal-token": token})
    try:
        with urllib.request.urlopen(req) as r:
            text = r.read().decode()
    except urllib.error.HTTPError as e:
        text = f"HTTP {e.code}"
    seen["tools"].append([name, body, text])
    save()
    return text


def usage(inp, out, cached=0):
    return {"input": inp, "output": out, "cacheRead": cached, "cacheWrite": 0, "totalTokens": inp + out + cached}


def say(text, u, error=None):
    emit(type="message_update", usage=u, assistantMessageEvent={"type": "text_delta", "contentIndex": 0, "delta": text})
    msg = {"role": "assistant", "content": [{"type": "text", "text": text}], "usage": u}
    if error:
        msg.update(stopReason="error", errorMessage=error)
    emit(type="message_end", message=msg)
    emit(type="agent_settled", aborted=False)


def set_speed(n):
    with open("pkg/mod.py") as f:
        lines = [x for x in f.read().splitlines() if "BROKEN" not in x]
    with open("pkg/mod.py", "w") as f:
        f.write("\n".join([f"SPEED = {n}"] + lines[1:]) + "\n")


def work():
    tool("watch")
    tool("measure", token="wrong")                 # refused without the run's token
    with open("pkg/other.py", "a") as f:           # an edit outside the target files: reported, not refused
        f.write("# scratch\n")
    set_speed(2)
    if PLAN == "stall":
        time.sleep(60)                             # the harness kills the session at the time cap
    tool("measure")                                # snapshot 1
    tool("submit", snapshot=1)
    with open("pkg/mod.py", "a") as f:
        f.write("BROKEN = True\n")
    tool("measure")                                # snapshot 2: rejected by the evaluator
    tool("submit", snapshot=2)                     # refused
    tool("submit", snapshot=9)                     # no such snapshot
    if PLAN == "cut":
        set_speed(4)
        tool("measure")                            # snapshot 3: better, never submitted
        emit(type="message_update", usage=usage(10_000_000, 0),
             assistantMessageEvent={"type": "text_delta", "contentIndex": 0, "delta": "thinking"})
        time.sleep(60)                             # the harness kills the session at the money cap
    say("Snapshot 1 is submitted.", usage(1000, 100, cached=500))


for line in sys.stdin:
    cmd = json.loads(line)
    if cmd["type"] == "get_state":
        emit(id=cmd["id"], type="response", command="get_state", success=True,
             data={"thinkingLevel": "medium", "model": {"id": "fake", "provider": "pws"}})
    elif cmd["type"] == "prompt":
        emit(id=cmd["id"], type="response", command="prompt", success=True, data={"disposition": "started"})
        seen["prompts"].append(cmd["message"])
        save()
        n = len(seen["prompts"])
        if PLAN in ("always_error", "auth_error"):
            say("", usage(1000, 0), error="401 invalid api key" if PLAN == "auth_error" else "503 overloaded")
        elif PLAN == "provider_error" and n == 1:
            say("", usage(0, 0), error="503 overloaded")
        elif n == 1 or (PLAN == "provider_error" and n == 2):
            work()
        else:
            say("Nothing more to try.\n\nDONE", usage(1200, 10, cached=1000))
