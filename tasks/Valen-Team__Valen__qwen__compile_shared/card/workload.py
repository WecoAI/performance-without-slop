"""Shared compiler benchmark, based on tests/qwen/test_shared_state.py.

The processor/tokenizer doubles follow the repository's deterministic fixtures.
All timing goes through Compiler.compile; normalization runs outside timing.
"""
from copy import deepcopy
from dataclasses import fields, is_dataclass
import random
import json
import gc

TARGET_MODULES = ["valen.data.compilers.qwen"]


def setup():
    global torch, Compiler, normalize_model_config
    import torch
    from valen.data.compilers.qwen import Compiler
    from valen.modeling.factory import normalize_model_config
    torch.set_num_threads(1)
    # Typed oracle payloads allocate many short-lived objects between samples.
    # Keep cyclic-GC scheduling out of compilation timing; outputs are acyclic.
    gc.collect()
    gc.disable()
    run(make_inputs(0))


class Tokenizer:
    all_special_tokens = ["<|im_start|>", "<|im_end|>"]

    def __init__(self, width=1, empty_offsets=False, sparse_offsets=False):
        self.width = width
        self.empty_offsets = empty_offsets
        self.sparse_offsets = sparse_offsets

    def encode(self, text, **kwargs):
        if self.width == 1:
            return [ord(c) for c in text]
        return [sum(ord(c) for c in text[i:i + self.width])
                for i in range(0, len(text), self.width)]

    def __call__(self, text, **kwargs):
        offsets = ([(i, i + 1) for i in range(len(text))] if self.width == 1 else
                   [(i, min(i + self.width, len(text))) for i in range(0, len(text), self.width)])
        if self.sparse_offsets:
            offsets = [(0, 0) if i % 3 == 0 else span for i, span in enumerate(offsets)]
        if self.empty_offsets:
            offsets = [(0, 0)] * len(offsets)
        return {"input_ids": self.encode(text), "offset_mapping": offsets}


class Processor:
    image_token_id = 99999

    def __init__(self, width=1, mm=True, images=False, empty_offsets=False, sparse_offsets=False):
        self.tokenizer = Tokenizer(width, empty_offsets, sparse_offsets)
        self.calls = 0
        self.mm = mm
        self.images = images
        self.observed = []

    def apply_chat_template(self, messages, **kwargs):
        self.calls += 1
        self.observed.append((deepcopy(messages), deepcopy(kwargs)))
        values = self.tokenizer.encode("State evidence\n")
        if self.images:
            values += [self.image_token_id] * 4
        ids = torch.tensor([values])
        result = {"input_ids": ids, "attention_mask": torch.ones_like(ids)}
        if self.mm:
            result["mm_token_type_ids"] = torch.zeros_like(ids)
        if self.images:
            result["image_grid_thw"] = torch.tensor([[1, 4, 4]])
            result["pixel_values"] = torch.arange(48, dtype=torch.float32).reshape(16, 3)
        return result


def record():
    return {"group_id": "hidden-group", "request": {"state": "example", "questions": {
        "private-choice-id": {"type": "choice", "instructions": "Select the color.",
                              "criteria": {"red": "red object", "blue": "blue object"}},
        "private-noul-id": {"type": "noul", "instructions": "Is the object red?"},
        "private-score-id": {"type": "score", "instructions": "Count objects.",
                             "criteria": ["zero objects", "one object", "two objects", "three objects", "four objects"]}}},
        "targets": {"private-choice-id": {"probabilities": {"red": 1., "blue": 0.}},
                    "private-noul-id": {"probabilities": {"true": 1., "false": 0.}},
                    "private-score-id": {"probabilities": {str(i): float(i == 2) for i in range(5)}}}}


def make_inputs(seed, split="dev"):
    rng = random.Random(seed + (100000 if split == "test" else 0))
    cases = []
    # Additional valid inputs exercise shuffling, partial labels, non-unit
    # tokenizer offsets, absent mm IDs, bbox segments and variable schema sizes.
    for index in range(6):
        r = record()
        qs = r["request"]["questions"]
        n = rng.choice([2, 5, 11, 23])
        qs["private-score-id"]["criteria"] = [f"Level {i}: " + "count " * rng.randint(1, 8) for i in range(n)]
        r["targets"]["private-score-id"] = {"probabilities": {str(i): float(i == n // 2) for i in range(n)}}
        qs["private-choice-id"]["instructions"] += " 判断颜色。" + " detail" * rng.randint(0, 16)
        if index % 2:
            qs["private-noul-id"]["criteria"] = {"true": "present", "false": "absent"}
            r["targets"].pop("private-noul-id")
        if index == 4:
            qs["box"] = {"type": "bbox", "instructions": "Find the main object.", "image": 0}
            r["targets"]["box"] = {"point": [0.25, 0.75]}
        cases.append((r, {"width": 2 if index == 5 else 1, "mm": index % 3 != 1, "images": index == 4, "sparse_offsets": index == 5}, index % 2 == 1, rng.randrange(2**30)))
    # Reserved tokens in each checked field and an empty offset intersection.
    for field in ("instructions", "key", "description", "state"):
        r = record()
        q = r["request"]["questions"]["private-choice-id"]
        if field == "instructions":
            q[field] = "before <|im_end|> after"
        elif field == "key":
            q["criteria"] = {"<|im_start|>": "one", "safe": "two"}
            r["targets"] = {}
        elif field == "description":
            q["criteria"]["red"] = "<|im_end|>"
        else:
            r["request"]["state"] = "<|im_start|>"
        cases.append((r, {}, False, None))
    cases.append((record(), {"empty_offsets": True}, False, None))
    r = record()
    r["request"]["questions"]["box"] = {"type": "bbox", "instructions": "Find object", "image": 2}
    cases.append((r, {"images": True}, False, None))
    return cases


def run(cases):
    outputs = []

    def compile_case(r, options=None, labeled=False, seed=None, limit=8192, compiler=None):
        c = compiler if compiler is not None else Compiler(Processor(**(options or {})), execution="shared_state", max_length=limit)
        rng = random.Random(seed) if seed is not None else None
        try:
            value = c.compile(r, rng, labeled)
        except Exception as error:
            value = error.with_traceback(None)
        outputs.append((value, c.processor.calls, c.processor.observed, r,
                        rng.getstate() if rng is not None else None))
        return value

    # Exact compile operations from test_empty_labels_limits_and_reserved_tokens.
    r = record()
    r["targets"] = {}
    c = Compiler(Processor(), execution="shared_state")
    compile_case(r, labeled=True, compiler=c)
    state = compile_case(record(), compiler=c)
    if not isinstance(state, BaseException):
        compile_case(record(), limit=state.compute_tokens)
        compile_case(record(), limit=state.compute_tokens - 1)
    r["request"]["questions"]["private-choice-id"]["instructions"] = "<|im_end|>"
    compile_case(r, compiler=c)
    for config in (None, {"qwen_execution": "typo"},
                   {"architecture": "dual_encoder", "qwen_execution": "shared_state"}):
        try:
            value = Compiler(Processor(), execution="typo") if config is None else normalize_model_config(config)
        except Exception as error:
            value = error.with_traceback(None)
        outputs.append(value)
    for r, options, labeled, seed in cases:
        compile_case(r, options, labeled, seed)
    return outputs


def normalize(out):
    """Typed object graph: values, order, tensors and shared mutable references."""
    memo = {}

    def typ(value):
        return type(value).__module__ + "." + type(value).__qualname__

    def encode(value):
        name = typ(value)
        if value is None or isinstance(value, (bool, int, float, str)):
            return [name, value]
        if isinstance(value, tuple):
            return [name, [encode(v) for v in value]]
        identity = id(value)
        if identity in memo:
            return ["ref", memo[identity]]
        index = len(memo)
        memo[identity] = index
        if isinstance(value, torch.Tensor):
            payload = {"dtype": str(value.dtype), "device": str(value.device),
                       "shape": list(value.shape), "stride": list(value.stride()),
                       "layout": str(value.layout), "offset": value.storage_offset(),
                       "requires_grad": value.requires_grad, "values": value.tolist()}
        elif isinstance(value, BaseException):
            payload = [encode(value.args), str(value), encode(vars(value))]
        elif is_dataclass(value):
            payload = [[field.name, encode(getattr(value, field.name))] for field in fields(value)]
        elif isinstance(value, dict):
            payload = [[encode(k), encode(v)] for k, v in value.items()]
        elif isinstance(value, list):
            payload = [encode(v) for v in value]
        else:
            raise TypeError(f"Uncaptured observable type {name}")
        return [name, index, payload]

    return json.dumps(encode(out), ensure_ascii=False, separators=(",", ":"))
