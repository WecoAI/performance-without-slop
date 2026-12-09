"""Public MinerU v2 conversion: a 180-page span export plus semantic cases."""
import random
from collections import UserDict

TARGET_MODULES = ['raganything.mineru_content']

def setup():
    global target
    from raganything.mineru_content import convert_mineru_content_list_v2 as target

def make_inputs(seed, split='dev'):
    rng = random.Random(seed)
    words = ['method', 'uses', 'a', 'local', 'feature', 'of', 'the', 'model,', 'and']
    pages = []
    for page in range(180):
        blocks = []
        for paragraph in range(6):
            spans = [{'type': 'equation_inline', 'content': 'x^2'} if i % 17 == 0
                     else {'type': 'text', 'content': rng.choice(words)} for i in range(60)]
            blocks.append({'type': 'paragraph', 'content': {'paragraph_content': spans},
                           'bbox': [0, paragraph * 100, 600, paragraph * 100 + 90]})
        pages.append(blocks)
    values = [None, '', 0, False, True, 3.5, ' plain ', [], (), {},
              ['ひら', 'がな'], ['カタ', 'カナ'], ['한국', '사람'], ['ＡＢ', 'ＣＤ'],
              ['かな', '。'], ['A ', {'type': 'hyperlink', 'content': 'linked text',
               'children': ['ignored']}, {'type': 'equation_inline', 'content': 'x'}, ' works.'],
              {'type': 'inline_equation', 'text': '$x$'}, {'type': 'equation_inline', 'content': ''},
              {'content': [], 'children': ['child', 'text']}, {'content': 0, 'text': 'fallback'},
              {'children': ('nested', {'text': 'link'})}, UserDict({'text': 'mapping'}),
              ['(', 'word', ')', ',', 'next', '\n', 'line'], ['  ', '', 'z', ' ']]
    for key in ['title_content', 'paragraph_content', 'math_content', 'code_content', 'algorithm_content', 'text']:
        values.append({key: [{'content': 'first'}, {'content': 'second'}]})
    cases = [(pages, False)]
    for value in values:
        cases.append(([[{'type': 'paragraph', 'content': {'paragraph_content': value}}]], False))
    cases.extend([(x, False) for x in [[], [{}], [['bad']], [[{}]]]])
    for typ, key in [('title', 'title_content'), ('image', 'image_caption'), ('table', 'table_caption'),
                     ('chart', 'chart_content'), ('code', 'code_content'), ('algorithm', 'algorithm_content'),
                     ('ref_text', 'ref_text_content'), ('page_header', 'page_header_content')]:
        cases.append(([[{'type': typ, 'content': {key: ['a', {'type': 'equation_inline', 'content': 'b'}]},
                        'anchor': ' anchor ', 'page_idx': '3'}]], True))
    cases.append(([[{'type': 'list', 'content': {'list_items': [{'item_content': ['one', 'two']}, {'text': 'three'}]}}]], False))
    return cases

def run(inputs):
    results = []
    for payload, layout in inputs:
        try:
            results.append(('return', target(payload, include_layout_blocks=layout)))
        except Exception as exc:
            results.append(('exception', type(exc).__module__, type(exc).__qualname__, str(exc), exc.args))
    return results

def normalize(out):
    if isinstance(out, dict):
        return ['dict', [[normalize(k), normalize(v)] for k, v in out.items()]]
    if isinstance(out, (list, tuple)):
        return [type(out).__name__, [normalize(v) for v in out]]
    return [type(out).__name__, out]
