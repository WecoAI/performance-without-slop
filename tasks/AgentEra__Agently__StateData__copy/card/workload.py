"""Execute three independent model turns using repository compatibility fixtures.

Mirrors the quick-prompt isolation and completed-execution contracts. Agent
construction and definition configuration are untimed. Supplemental copy cases
cover isolation, subclasses, shared leaves and exception fallback semantics.
"""
import datetime
import importlib.util
import json
import random
import tempfile
from collections import OrderedDict, namedtuple
from decimal import Decimal
from pathlib import Path

TARGET_MODULES = ['agently.utils.StateData']


class Payload:
    def __init__(self, value):
        self.value = value


class StringValue(str):
    pass


Pair = namedtuple('Pair', 'left right')


def setup():
    global StateData, agent, requester, workspace_directory, definition_contract
    import agently
    from agently.utils import StateData
    test_file = Path(agently.__file__).resolve().parents[1] / 'tests/test_agent_execution_compatibility.py'
    spec = importlib.util.spec_from_file_location('copy_contract_fixture', test_file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    requester = module.MockAgentExecutionCompatibilityRequester
    workspace_directory = tempfile.TemporaryDirectory(prefix='agently-copy-runtime-')
    settings = module.Agently.settings
    had_workspace_settings = 'task_workspace' in settings._data
    original_workspace_settings = settings.get('task_workspace', inherit=False)
    temporary_workspace_settings = dict(original_workspace_settings or {})
    temporary_workspace_settings['default_parent'] = workspace_directory.name
    settings.set('task_workspace', temporary_workspace_settings)
    try:
        agent = module._create_test_agent('runtime-copy-contract')
    finally:
        if had_workspace_settings:
            settings.set('task_workspace', original_workspace_settings)
        else:
            settings.pop('task_workspace')
    agent.settings.set('task_workspace.root', workspace_directory.name)
    # Preserve the original definition benchmark as untimed setup. Timed calls
    # below perform the independent execution lifecycle from compatibility tests.
    builder = agent.define(
        prompt={'system': 'Reply briefly.'},
        settings={'runtime.session_id': 'runtime-copy-session'},
        policy={'handler': 'default'},
    )
    definition_contract = (builder.info({'tenant': 'support'}) is builder,
                           agent.agent_prompt.get(inherit=False))
    run(make_inputs(0))


def make_inputs(seed):
    rng = random.Random(seed)
    return rng.randrange(10**6), rng.choice(['demo', 'support', '研究'])


def copy_contract(number):
    external = Payload({'value': number})
    shared = [number, {'ok': True}]
    source = {
        'scalars': [None, False, True, number, -number, number / 7, complex(2, 3), 'text', b'bytes'],
        'containers': [[], {}, (), set(), (number, [1, 2]), {1, 2, 3}, frozenset({4, 5})],
        'subclasses': [OrderedDict([('second', 2), ('first', 1)]), Pair(1, [2]), StringValue('subclass')],
        'fallbacks': [bytearray(b'abc'), memoryview(b'abc'), range(2, 9, 2), slice(1, 4, 2)],
        'external': [external, Decimal('1.25'), datetime.date(2026, 1, 2), Path('relative/path'), str],
        'first': shared,
        'second': shared,
        ('key', number): {'ordered': [3, 2, 1]},
    }
    state = StateData(name='copy-contract')
    state.set('payload', source)
    stored = state.get(inherit=False)
    view = state.get('payload')
    identities = {
        'source_isolated': state._data['payload'] is not source,
        'shared_copied_twice': state._data['payload']['first'] is not state._data['payload']['second'],
        'custom_preserved': view['external'][0] is external,
        'memoryview_preserved': view['fallbacks'][1] is source['fallbacks'][1],
        'keys_preserved': next(k for k in state._data['payload'] if isinstance(k, tuple)) is next(k for k in source if isinstance(k, tuple)),
    }
    view['first'].append('view-only')
    view['fallbacks'][0].append(100)
    source['second'].append('source-only')
    parent = StateData({'nested': {'x': [number]}, 'items': [1, 2], 'tags': {1, 2}}, name='parent')
    child = StateData({'nested': {'y': number}, 'items': [2, 3], 'tags': {2, 3}}, parent=parent, name='child')
    merged = child.get()
    merged['nested']['x'].append('view-only')
    errors = []
    try:
        state.set('payload.scalars.invalid', 2)
    except Exception as exc:
        errors.append((type(exc).__module__, type(exc).__qualname__, str(exc)))
    return stored, view, state.get(inherit=False), source, identities, merged, child.get(inherit=False), parent.get(inherit=False), errors


def run(inputs):
    number, tenant = inputs
    requester.reset()
    replies = []
    executions = []
    errors = []
    # Mirrors test_agent_quick_prompt_start_creates_isolated_execution_each_turn
    # and test_completed_agent_execution_reconfiguration_requires_new_execution.
    for index in range(3):
        execution = agent.input(f'{tenant}-turn-{number}-{index}').output(
            {'reply': (str,)}, format='json')
        replies.append(execution.start())
        executions.append(execution)
    try:
        executions[-1].input('cannot reuse a completed execution')
    except Exception as exc:
        errors.append((type(exc).__module__, type(exc).__qualname__, str(exc)))
    return {
        'replies': replies,
        'requests': requester.requests,
        'attempts': requester.attempts,
        'execution_types': [type(item) for item in executions],
        'independent_executions': len({id(item) for item in executions}) == 3,
        'unique_execution_ids': len({item.id for item in executions}) == 3,
        'execution_prompts': [item.prompt.get(inherit=False) for item in executions],
        'agent_prompt': agent.agent_prompt.get(inherit=False),
        'request_prompt': agent.request.prompt.get(inherit=False),
        'definition_contract': definition_contract,
        'errors': errors,
        'copy_contract': copy_contract(number),
    }


def _normalize_value(value, seen):
    cls = type(value)
    tag = f'{cls.__module__}.{cls.__qualname__}'
    if value is None or cls in (bool, int, str):
        return [tag, value]
    if cls is float:
        return [tag, value.hex()]
    if cls is complex:
        return [tag, value.real.hex(), value.imag.hex()]
    if isinstance(value, type):
        return [tag, value.__module__, value.__qualname__]
    if isinstance(value, (dict, list, tuple, set, bytearray, Payload)):
        identity = id(value)
        if identity in seen:
            return ['ref', seen[identity]]
        seen[identity] = len(seen)
        ref = seen[identity]
    else:
        ref = None
    if isinstance(value, dict):
        data = [[_normalize_value(k, seen), _normalize_value(v, seen)] for k, v in value.items()]
    elif isinstance(value, (list, tuple)):
        data = [_normalize_value(v, seen) for v in value]
    elif isinstance(value, (set, frozenset)):
        data = sorted((_normalize_value(v, seen) for v in value), key=lambda v: json.dumps(v, sort_keys=True))
    elif isinstance(value, (bytes, bytearray, memoryview)):
        data = bytes(value).hex()
    elif isinstance(value, range):
        data = [value.start, value.stop, value.step]
    elif isinstance(value, slice):
        data = [_normalize_value(value.start, seen), _normalize_value(value.stop, seen), _normalize_value(value.step, seen)]
    elif isinstance(value, Payload):
        data = _normalize_value(vars(value), seen)
    elif isinstance(value, (str, Decimal, datetime.date, Path)):
        data = str(value)
    else:
        raise TypeError(f'Unnormalized output type: {tag}')
    return [tag, ref, data]


def normalize(out):
    """Tag every type, retain mapping/sequence order and mutable alias topology.

    The module-level recursive encoder avoids a self-referencing closure whose
    collection could otherwise fall into a subsequent timed sample.
    """
    return json.dumps(_normalize_value(out, {}), ensure_ascii=True, separators=(',', ':'))
