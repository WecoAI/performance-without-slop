"""Taskboard final-artifact cap regression, plus sanitizer contract coverage.

The primary path mirrors test_taskboard_final_artifact_evidence_survives_taskboard_view_cap.
No network, model request, startup or configuration construction is timed.
"""
import datetime
import enum
import json
import random
import typing
from collections import OrderedDict, UserDict
from collections.abc import Mapping
from types import MappingProxyType

TARGET_MODULES = ['agently.utils.DataFormatter']


class Label(str):
    pass


class Count(int):
    pass


class Color(enum.Enum):
    RED = 'red'
    BLUE = 'blue'


class Rank(enum.IntEnum):
    FIRST = 1
    SECOND = 2


class TextObject:
    def __str__(self):
        return 'stable fallback text'


class BadText:
    def __str__(self):
        raise ValueError('cannot render value')


def setup():
    global AgentTask, evidence_ledger_view, DataFormatter, StateData, Schema
    from agently.core.application.AgentTask import AgentTask
    from agently.builtins.plugins.AgentExecution.long_task.EvidenceLedger import evidence_ledger_view
    from agently.utils import DataFormatter
    from agently.utils.StateData import StateData
    from pydantic import BaseModel, Field

    class Schema(BaseModel):
        title: str = Field(description='Title')
        rows: list[dict[str, int]]
        choice: typing.Literal['a', 'b']
        optional: typing.Optional[int]

    run(make_inputs(0))


def make_inputs(seed):
    r = random.Random(seed)
    cases = []
    # The first case is the exact repository regression fixture; the second
    # varies content, order, duplicates, and the evidence count near the cap.
    for variant in (False, True):
        count = r.choice((119, 120, 121, 140, 161)) if variant else 140
        items = [dict(id=f'action-evidence-{i}', kind='agent_task.action.result',
                      status='ok', body_state='bounded',
                      body=f'previous evidence {i}') for i in range(count)]
        final = dict(id='task_workspace_artifact_readback:agent_task.taskboard.final:final.md',
                     kind='task_workspace_artifact.readback', status='ok',
                     body_state='bounded', path='final.md',
                     body='# Final\n\nVerifier-visible final artifact body.')
        view = {'evidence_items': items}
        additional = [final]
        if variant:
            r.shuffle(items)
            for i, item in enumerate(items):
                item['body'] += f' seed={seed} token={r.randrange(100000)}'
                if i % 17 == 0:
                    item['metadata'] = {'count': i, 'valid': bool(i % 2), 'missing': None,
                                        'parts': [i, i / 3, ('source', str(seed))]}
            items.append(dict(final, body='older duplicate'))
            additional.append(dict(final, body='later duplicate'))
            view['metadata'] = OrderedDict((('seed', seed), ('tags', ['task', 'final'])))
        cases.append((view, additional))
    return cases, seed


def make_probes(seed):
    state = StateData({'group': {'number': seed, 'nested': [True, None, {'x': 3}]}}, name='probe')
    probes = [
        None, True, False, seed, -0.0, 1.25, '', 'unicode λ\n', Label('label'), Count(3),
        datetime.date(2026, 1, 2), datetime.datetime(2026, 1, 2, 3, 4, tzinfo=datetime.timezone.utc),
        {}, [], (), set(), {1, 2, 3}, (int, 'quantity'),
        OrderedDict(((2, 'two'), ('1', 'first'), (1, 'replacement'))),
        UserDict({1: MappingProxyType({'value': (int, 'quantity'), 'nested': [True, None]})}),
        state, state.namespace('group'), Color, Color.RED, Rank, Rank.FIRST,
        Schema, Schema(title='t', rows=[{'x': 2}], choice='a', optional=None),
        int, type(None), list[int], dict[str, int], tuple[int, str], typing.Union[int, str],
        typing.Literal['a', 2], int | str, typing.Any, typing.List, typing.Dict,
        bytes([0, 255]), bytearray(b'ab'), frozenset((1, 2)), TextObject(), BadText(),
        {Schema},  # sanitizing a model class produces an unhashable set element
    ]
    return probes


def _call(fn, *args, **kwargs):
    try:
        return ('return', fn(*args, **kwargs))
    except Exception as exc:
        return ('raise', type(exc).__module__, type(exc).__qualname__, str(exc), exc.args)


def run(inputs):
    cases, seed = inputs
    probes = make_probes(seed)
    results = []
    for view, additional in cases:
        merged = _call(AgentTask._taskboard_evidence_view_with_additional_items, view, additional)
        ledger = (_call(evidence_ledger_view, merged[1], max_items=120, body_chars=2400)
                  if merged[0] == 'return' else None)
        # Both intermediate and final values are observable. Include source
        # containers so a candidate cannot pass by mutating the input.
        results.append((merged, ledger, view, additional))
    probe_results = [(_call(DataFormatter.sanitize, value, remain_type=flag), value)
                     for flag in (False, True) for value in probes]
    # Verify fresh nested containers using mutation, as in the native test.
    source = {'observations': [{'result': {'count': 3}}]}
    copied = _call(DataFormatter.sanitize, source)
    if copied[0] == 'return':
        try:
            copied[1]['observations'][0]['result']['count'] = 99
        except Exception as exc:
            copied = ('mutation_raise', type(exc).__qualname__, str(exc))
    return results, probe_results, source, copied


def normalize(out):
    """Encode a typed token stream without allocating a parallel object tree.

    Container lengths delimit tokens; mappings keep insertion order. Unordered
    sets use sorted member encodings. Float hex preserves signed zero exactly.
    """
    tokens = []
    tags = {}

    def encode(value):
        cls = type(value)
        tag = tags.get(cls)
        if tag is None:
            tag = cls.__module__ + '.' + cls.__qualname__
            tags[cls] = tag
        tokens.append(tag)
        if value is None:
            tokens.append(None)
        elif isinstance(value, enum.Enum):
            tokens.append(value.name)
            encode(value.value)
        elif isinstance(value, (str, bool, int)):
            tokens.append(value)
        elif isinstance(value, float):
            tokens.append(value.hex())
        elif isinstance(value, Mapping):
            tokens.append(len(value))
            for key, item in value.items():
                encode(key)
                encode(item)
        elif isinstance(value, (list, tuple)):
            tokens.append(len(value))
            for item in value:
                encode(item)
        elif isinstance(value, (set, frozenset)):
            tokens.append(len(value))
            tokens.extend(sorted(normalize(item) for item in value))
        elif isinstance(value, type):
            tokens.extend((value.__module__, value.__qualname__))
        elif isinstance(value, (bytes, bytearray)):
            tokens.append(value.hex())
        elif isinstance(value, (datetime.date, datetime.datetime)):
            tokens.append(value.isoformat())
        elif hasattr(value, 'model_dump'):
            encode(value.model_dump())
        elif isinstance(value, StateData) or type(value).__name__ == 'StateDataNamespace':
            encode(value.data)
        else:
            try:
                tokens.extend(('str', str(value)))
            except Exception as exc:
                tokens.extend(('str_raises', type(exc).__qualname__, str(exc)))
    encode(out)
    return json.dumps(tokens, ensure_ascii=False, separators=(',', ':'))
