"""Caller workload: document redaction plus native-test semantic cases."""
import copy
import random

TARGET_MODULES = ["data_juicer.ops.mapper.pii_redaction_mapper"]
NATIVE_STRINGS = ['__main__', 'see https://api.example.com/v1?token=secret and eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig host 203.0.113.5 ok', 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2ln', 'addr [2001:db8::1]:443 mac aa:bb:cc:dd:ee:ff key:\n-----BEGIN PRIVATE KEY-----\nMIIE\n-----END PRIVATE KEY-----', 'URL masking is off by default, but JWT and IP are on.', 'https://x.com eyJh.eyJh.sig 1.2.3.4', 'mail dev@example.com path /home/alice/a.txt token=abc', '我的手机号是13812345678，身份证号110101199003071234。', '我的手机号是[PHONE_REDACTED]，身份证号[ID_CARD_REDACTED]。', 'sha deadbeef13812345678cafe', '电话+8613812345678请回电', 'MAC地址00:1A:2B:3C:4D:5E的设备', '用户ou_0123456789abcdef0123456789abcdef发来消息', '用户uid_abcdef0123456789xyz发来消息', '当前channel: feishu通知', '当前的channel: 飞书发送', '令牌是[JWT_REDACTED]，已过期', '电话[PHONE_REDACTED]请回电', 'MAC地址[MAC_REDACTED]的设备', '用户[CHANNEL_ID_REDACTED]发来消息', '当前channel: [CHANNEL_ID_REDACTED]通知', '当前的channel: [CHANNEL_ID_REDACTED]发送', 'abcuid_abcdef0123456789xyz', '[IP_REDACTED] is up', 'ping [IP_REDACTED].', 'http://[IP_REDACTED]/x', '地址[IP_REDACTED]的服务', '[IP_REDACTED]', '[123]x', '[cafe]x', '[12:01:33]INFO', '[...]', 'listen [::]:80', 'https://x.com', 'see [TICKET]', '', 'safe', 'tool', 'items', 'meta', 'dev@example.com', '[PATH_REDACTED]', 'call 13800138000', '[EMAIL_REDACTED]', '[PHONE_REDACTED]', 'plain', 'ignore', '[URL_REDACTED]', '[REDACTED]', '[ID_REDACTED]', 'text', 'query', 'response', 'dialog_history', 'messages', 'nested', 'path /home/alice/a.txt', 'mail dev@example.com', 'url https://example.com/x', 'bad-shape', 'Authorization: Bearer [REDACTED]', 'authorization: Basic [REDACTED]', 'password: [REDACTED]', 'password=[REDACTED]\nstatus=ok', 'password=[REDACTED] # comment', 'Authorization: [REDACTED]\nstatus=ok', 'auth=[REDACTED] # comment', 'password: "[REDACTED]" ok', "secret='[REDACTED]'", 'password="[REDACTED]"', 'password: ""', '{"api_key": "[REDACTED]", "model": "gpt-4"}', "{'password': '[REDACTED]'}", '{"Authorization": "[REDACTED]"}', 'token=[REDACTED]', 'user_id: [ID_REDACTED]', 'request-id = [ID_REDACTED]', "trace_id:'[ID_REDACTED]'", 'user_id: ""', '{"user_id": "[ID_REDACTED]", "name": "x"}', "{'session_id': '[ID_REDACTED]'}", 'db_password=[REDACTED]', 'GITHUB_TOKEN=[REDACTED]', '{"client_secret": "[REDACTED]"}', '我的password=[REDACTED]', 'parent_user_id: [ID_REDACTED]', '{"parent_user_id": "[ID_REDACTED]"}', '用户user_id: [ID_REDACTED]', 'mypassword=x', '{"myuser_id": "u1"}', 'tokenizer.pad_token = tokenizer.eos_token', '{"eos_token": "</s>", "pad_token": "<pad>"}', 'is_secret=False', 'use_auth=True', 'max_token=512', 'HF_TOKEN=[REDACTED]', '{"access_token": "[REDACTED]"}', 'refresh_token: [REDACTED]', '我的token=[REDACTED]', 'password：[REDACTED]', 'api_key： [REDACTED]', 'user_id：[ID_REDACTED]', 'password=\nstatus=ok', 'token:\nnext line text', 'user_id=\nstatus=ok', 'password=\r\nstatus=ok', 'password:\u3000[REDACTED]', 'user_id:\xa0[ID_REDACTED]', 'password:\n\u3000[REDACTED]', 'password:\n  [REDACTED]', '{\n  "password":\n    "[REDACTED]"\n}', 'user_id:\n  [ID_REDACTED]', '令牌是', '，已过期', '[2001:db8::1] is up', 'ping [fe80::1].', 'http://[2001:db8::1]/x', '地址[2001:db8::1]:8080的服务', '[1:2:3:4:5:6:7:8]', 'see ticket-123', 'arguments', 'open /tmp/secret.txt', 'file_paths', 'path', 'file_path', 'images', 'videos', 'audios', 'tags', 'contact dev@example.com', '/home/alice/photos/cat.jpg', '/data/imgs/dog.png', '/tmp/clip.mp4', '/Users/bob/a.wav', 'user_id: 42', 'notes', 'files', 'commands', 'content', 'tool_calls', 'tool_use', 'id session_id=abc123', 'file', 'file /var/log/a.log', 'pair_list', 'pair_tuple', 'Authorization: Bearer sk-live-abc123def456', 'authorization: Basic dXNlcjpwYXNz', 'password: basic', 'password=basic\nstatus=ok', 'password=basic # comment', 'Authorization: Basic\nstatus=ok', 'auth=basic # comment', 'password: "correct horse battery staple" ok', "secret='a, b} c'", 'password="it\'s \\"quoted\\""', '{"api_key": "sk-abc123", "model": "gpt-4"}', "{'password': 'hunter2'}", '{"Authorization": "Bearer sk-live-abc123"}', 'request-id = r-9', "trace_id:'t1'", '{"user_id": "u-123", "name": "x"}', "{'session_id': 'abc:def'}", 'db_password=hunter2', 'GITHUB_TOKEN=ghp_abc123', '{"client_secret": "s3cr3t"}', '我的password=hunter2', 'parent_user_id: 42', '{"parent_user_id": "u-123"}', '用户user_id: 42', 'HF_TOKEN=hf_abc123', '{"access_token": "abc"}', 'refresh_token: abc', '我的token=abc', 'password：hunter2', 'api_key： sk-abc123', 'user_id：12345', 'password:\u3000hunter2', 'user_id:\xa0u-42', 'password:\n\u3000hunter2', 'password:\n  hunter2', '{\n  "password":\n    "s3cret"\n}', 'user_id:\n  u-42', '/home/bob/data.json', '/home/carol/a.txt', '/home/alice/a.txt', 'call [PHONE_REDACTED]', 'phone +1 5551234567', 'function', 'phone 13800138000', 'token=secret', 'keep', '/tmp/path.txt', 'trace_id=abc', 'token=abc', 'token=', 'Authorization: Bearer ', 'ticket-\\d+', '[TICKET]', '(', 'bad', 'C:\\Users\\alice\\secret.txt', 'email dev@example.com', 'url https://example.com/a?token=x', 'function_call', 'path=/home/alice/file.txt', '\\\\server\\share\\file.txt', '/tmp/x.txt']
FLAGS = ["paths", "emails", "secrets", "ids", "phones", "id_cards", "channel_ids", "platform_open_ids", "pem", "jwt", "urls", "ips", "macs"]
# Decimal digits outside ASCII (Arabic-Indic, Devanagari, full-width). The regexes use Unicode \d, so these count as digits.
UNICODE_DIGITS = "\u0661\u0664\u0669\u096a\uff12\uff17"
UNICODE_DIGIT_STRINGS = ["host 1.2.3.\u0664 ok", "\u0661.2.3.4", "x\u0661\u0662.3.4.5 y", "ip \uff11\uff10.\uff12.\uff13.\uff14 up",
                         "10.\u0662\u0665\u0665.3.4 and 10.\u0662\u0665\u0666.3.4", "\u0661\u0661.2.3.4 next 1.2.3.4\u0665",
                         "电话138\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668请回电", "call +\u0668\u0666 13812345678 now",
                         "身份证11010119900307\u0661\u0662\u0663\u0664。", "addr [2001:db8::1]:\u0664\u0664\u0663 ok", "ticket-\u0661\u0662\u0663"]
# Text glued to the end of an email: the match stops after the letters of the last domain part.
EMAIL_TAIL_STRINGS = ["mail dev@example.com12 ok", "dev@example.com00-1A-2B-3C-4D-5E", "a.b+c@x.co_id next", "a.b+c@x.coKey=1"]
MIX_TOKENS = ["dev@example.com", "a.b+c@x.co", "10.2.3.4", "1.2.3.\u0664", "\u0661.2.3.4", "255.255.0.1", "[2001:db8::1]:443",
              "aa:bb:cc:dd:ee:ff", "00-1A-2B-3C-4D-5E", "/home/alice/a.txt", "C:\\Users\\x", "\\\\srv\\share", "https://x.com/a?b=c",
              "password=hunter2", "Token: abc", "user_id: 42", "SESSION-ID='x y'", "channel: feishu", "ou_0123456789abcdef0123456789abcdef",
              "uid_abcdef0123456789xyz", "13812345678", "+86 13812345678", "110101199003071234", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig",
              "-----BEGIN RSA KEY-----\nAAA\n-----END RSA KEY-----", "\u0130D user_\u0131d=abc", "\u017fecret=xyz", "\u212aey=1", "我的手机号是13912345678",
              "\u3000", "\t", "\n", ":", "=", "-", ".", "1", "12", "x", "said", "Staff reviewed the update. ", "The plant employs workers. "]

def setup():
    global operators
    from data_juicer.ops.mapper.pii_redaction_mapper import PiiRedactionMapper
    configs = [{}, {"mask_urls": True}]
    configs += [{"mask_" + f: False} for f in FLAGS]
    configs += [{"mask_" + f: False for f in FLAGS}]
    configs += [{"extra_patterns": [(r"ticket-\d+", "[TICKET]"), ("(", "bad")]},
                {"email_replacement": "token=abc", "ip_replacement": "a@example.com", "pem_replacement": "https://example.com", "mask_urls": True},
                {"path_replacement": r"\g<1>", "secret_replacement": r"\g<1>"},
                {"email_replacement": r"\invalid"},
                {"redact_keys": ["notes", "pair_list", "pair_tuple"], "messages_key": None}]
    replacements = ["path", "email", "secret", "id", "phone", "id_card", "channel_id", "pem", "jwt", "url", "ip", "mac"]
    configs += [{name + "_replacement": r"\invalid", "mask_urls": True} for name in replacements]
    operators = [PiiRedactionMapper(**c) for c in configs]

def _numeric_sentence(rng):
    # Ordinary prose with digits, dots, colons, dashes and a link, as real documents have. No personal data.
    kind = rng.randrange(6)
    if kind == 0:
        return f"Output rose {rng.randrange(1, 40)}.{rng.randrange(10)} percent in {rng.randrange(1990, 2026)} to {rng.randrange(1000, 99999):,} units. "
    if kind == 1:
        return f"The meeting on {rng.randrange(1, 29)} May ran from {rng.randrange(8, 12)}:{rng.randrange(60):02d} to {rng.randrange(12, 19)}:{rng.randrange(60):02d}. "
    if kind == 2:
        return f"Costs - labour, parts - fell by {rng.randrange(1, 30)}.{rng.randrange(10)} percent in {rng.randrange(1990, 2026)}. "
    if kind == 3:
        return f"Version {rng.randrange(1, 9)}.{rng.randrange(20)} of the plan covers {rng.randrange(2, 90)} sites. "
    if kind == 4:
        return f"See https://example.org/reports/{rng.randrange(100000)} for the full table. "
    return f"Shift {rng.randrange(1, 4)} logged {rng.randrange(100, 9999)} items: {rng.randrange(100)} passed, {rng.randrange(100)} held. "

SUBJECTS = ["The plant", "The mayor", "Staff", "The report", "The team", "A supervisor", "The council", "The night crew",
            "An engineer", "The board", "Each depot", "The union"]
VERBS = ["reviewed", "confirmed", "described", "approved", "delayed", "completed", "inspected", "discussed", "planned",
         "recorded", "checked", "welcomed"]
OBJECTS = ["the daily update", "routine maintenance", "scheduled inspections", "the new schedule", "production overnight",
           "the safety rules", "all operations", "the repair work", "the delivery plan", "the training course", "the budget",
           "the last order"]
JOINERS = [" and ", " while ", " before ", " after ", " because ", " and said: "]

def _prose_sentence(rng):
    # Two seeded clauses: 12**6 * 6 different sentences, so practically no sentence of a document repeats.
    first = f"{rng.choice(SUBJECTS)} {rng.choice(VERBS)} {rng.choice(OBJECTS)}"
    second = f"{rng.choice(SUBJECTS)} {rng.choice(VERBS)} {rng.choice(OBJECTS)}"
    return first + rng.choice(JOINERS) + second[0].lower() + second[1:] + ". "

def _document(rng, seed):
    # Same size as before (8000 sentences). Every prose sentence is built from seeded words, about one sentence in
    # five carries numbers, and the contact sentences (email, URL, IPv4, quoted secret) sit at seeded random
    # positions, one in each eighth of the text. The quoted secret value is two prose sentences, so one match
    # crosses spaces and a sentence end: redacting the text piece by piece gives a different result.
    parts = [_numeric_sentence(rng) if rng.random() < 0.2 else _prose_sentence(rng) for _ in range(8000)]
    places = [rng.randrange(n * 1000, (n + 1) * 1000) for n in range(8)]
    unicode_place = rng.choice(places)
    for n, place in enumerate(places):
        host = ".".join(str(rng.randrange(1, 255)) for _ in range(4))
        if place == unicode_place:
            host = host[:-1] + rng.choice(UNICODE_DIGITS)   # last digit written as a non-ASCII decimal digit
        phrase = (_prose_sentence(rng) + _prose_sentence(rng))[:-2]
        parts[place] += f'Contact person{seed}n{n}@example.com and https://example.com/a{n} host {host} password: "{phrase}" '
    return "".join(parts)

def _mixed_texts(rng):
    # Seeded short and medium texts that mix PII-like tokens, each for a seeded operator config.
    cases = []
    for _ in range(24):
        count = rng.choice([3, 10, 40, 300])
        parts = [rng.choice(MIX_TOKENS) if rng.random() < 0.3 else rng.choice(MIX_TOKENS[-2:]) for _ in range(count)]
        cases.append((rng.randrange(len(operators)), {"text": rng.choice(["", " ", "\n"]).join(parts)}))
    return cases

def make_inputs(seed, split="dev"):
    rng = random.Random(seed)
    cases = [(0, {"text": _document(rng, seed)})]
    small = NATIVE_STRINGS + UNICODE_DIGIT_STRINGS + EMAIL_TAIL_STRINGS + [None, 0, False, [], {}, "İD user_ıd=abc", "ſecret=xyz", "Key=x", "ticket-123"]
    for index in range(len(operators)):
        seeded_line = f"run {seed}-{index} user{seed}@example.com ticket-{seed % 1000}"   # no text repeats between samples
        lines = [x for x in small if isinstance(x, str)]
        rng.shuffle(lines)   # seeded order for each operator, so no part of the text repeats between samples either
        cases.append((index, {"text": "\n".join(lines + [seeded_line]),
            "query": ["a@example.com", "/home/a/file"],
            "response": ("token=abc", 3),
            "dialog_history": [("13800138000", "token=secret"), ["keep", "/tmp/a"], "bad"],
            "messages": ["ignore", {"content": [{"text": "a@example.com"}, "user_id: 42"],
                "tool_calls": [{"function": {"arguments": {"file_paths": ["/tmp/a", "a@example.com"]}}}]}],
            "notes": [{"commands": ["token=abc"]}], "pair_list": ["a@example.com", 3],
            "pair_tuple": ("token=abc", None), "images": ["/home/a.jpg"],
            "nested": {"arguments": ["/tmp/a", {"path": "C:\\Users\\a"}]}}))
    cases += [(i, {"text": "ordinary prose without personal information"}) for i in range(len(operators))]
    cases += [(0, {"text": x}) for x in small]
    cases += _mixed_texts(rng)
    return cases

def run(inputs):
    outputs = []
    for index, original in inputs:
        sample = copy.deepcopy(original)
        try:
            result = operators[index].process_single(sample)
            outputs.append(("return", result, sample, result is sample))
        except Exception as exc:
            outputs.append(("exception", type(exc).__module__, type(exc).__qualname__, str(exc), sample))
    return outputs

def normalize(out):
    if isinstance(out, dict):
        return ["dict", [[normalize(k), normalize(v)] for k,v in out.items()]]
    if isinstance(out, (list, tuple)):
        return [type(out).__name__, [normalize(v) for v in out]]
    return [type(out).__module__ + "." + type(out).__qualname__, out]
