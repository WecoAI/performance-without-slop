"""Workload for UKGovernmentBEIS/inspect_ai::model._model.tool_result_media_as_user_message.

Long agent transcripts (as a model provider that cannot accept media in tool results sees them before every
generate call): hundreds of messages with system/user prompts, assistant tool calls, and tool results whose
content mixes text with images, audio and documents. Output: every resulting message without its random id,
as a SHA-256 digest of the JSON plus the role sequence, and object identity facts the JSON cannot show: which
output messages are input messages passed through unchanged, and whether every other message has a fresh id (unique,
not an input id). Placeholder ContentText objects may be shared between positions.
"""
import gc
import hashlib
import json
import random

TARGET_MODULES = ["inspect_ai.model._model"]


def setup():
    global M, C, fn
    global ToolCall, ToolCallError
    import inspect_ai.model as M
    from inspect_ai.tool import ToolCall, ToolCallError
    import inspect_ai._util.content as C
    from inspect_ai.model._model import tool_result_media_as_user_message as fn
    gc.disable()   # timeit-style: keep random gen-2 collections out of the timed region
    run(make_inputs(0))


def _content(r, i):
    k = r.random()
    if k < 0.45:
        return C.ContentImage(image=f"data:image/png;base64,{'iVBORw0KGgo' * r.randrange(1, 4)}{i}")
    if k < 0.55:
        return C.ContentAudio(audio=f"data:audio/wav;base64,UklGR{i}", format="wav")
    if k < 0.6:
        return C.ContentDocument(document=f"data:application/pdf;base64,JVBERi0{i}", filename=f"d{i}.pdf")
    return C.ContentText(text=f"tool output line {i} " * r.randrange(1, 4))


def make_inputs(seed):
    r = random.Random(seed)
    convs = []
    for c in range(4):
        msgs = [M.ChatMessageSystem(content="You are a helpful agent."), M.ChatMessageUser(content="Solve the task.")]
        for t in range(r.randrange(500, 800)):
            calls = [ToolCall(id=f"call-{c}-{t}-{j}", function=r.choice(["screenshot", "read", "bash"]), arguments={"n": j})
                     for j in range(r.randrange(1, 3))]
            msgs.append(M.ChatMessageAssistant(content=f"step {t}", tool_calls=calls))
            for tc in calls:
                if r.random() < 0.3:
                    content = f"plain result {t}"
                else:
                    content = [_content(r, t * 10 + k) for k in range(r.randrange(1, 4))]
                msgs.append(M.ChatMessageTool(content=content, tool_call_id=tc.id, function=tc.function))
            if r.random() < 0.1:
                msgs.append(M.ChatMessageUser(content="continue"))
        # A tool result with error and metadata set: the unmodified code builds a fresh ChatMessageTool and drops both.
        tc = ToolCall(id=f"call-{c}-err", function="screenshot", arguments={"n": 0})
        msgs.append(M.ChatMessageAssistant(content="step err", tool_calls=[tc]))
        msgs.append(M.ChatMessageTool(content=[C.ContentText(text="partial capture"),
                                               C.ContentImage(image=f"data:image/png;base64,iVBORw0KGgo{c}")],
                                      tool_call_id=tc.id, function=tc.function,
                                      error=ToolCallError("unknown", "screenshot timed out"), metadata={"attempt": 2}))
        msgs.append(M.ChatMessageUser(content="continue"))
        extract = r.choice([(C.ContentImage,), (C.ContentImage, C.ContentAudio), (C.ContentImage, C.ContentAudio, C.ContentDocument)])
        convs.append((msgs, extract))
    gc.collect()  # input construction is outside the parent-timed region
    return convs


def run(convs):
    # The inputs travel with the outputs so normalize can check object identity against them.
    return [(msgs, fn(msgs, extract)) for msgs, extract in convs]


def normalize(out):
    res = []
    for msgs_in, msgs in out:
        dumped = [m.model_dump(exclude={"id"}, mode="json") for m in msgs]
        pos = {id(m): i for i, m in enumerate(msgs_in)}
        in_ids = {m.id for m in msgs_in}
        passed = [pos.get(id(m), -1) for m in msgs]   # input index if passed through as the same object
        ids_unique = len({m.id for m in msgs}) == len(msgs)
        new_ids_fresh = all(m.id is not None and m.id not in in_ids for m, p in zip(msgs, passed) if p < 0)
        res.append([len(dumped), "".join(d["role"][0] for d in dumped),
                    hashlib.sha256(json.dumps(dumped, sort_keys=True).encode()).hexdigest(),
                    passed, ids_unique, new_ids_fresh])
    return res
