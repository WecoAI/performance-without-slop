"""ExpandMacroMapper on batches of LaTeX papers.

Mirrors tests/ops/mapper/test_expand_macro_mapper.py: the operator's public
``process`` entry point receives a batch and expands the argument-free
\\newcommand / \\def macros of every text. The test fixtures are kept, joined by
arXiv-shaped papers (macro preamble plus a long body) and by small documents
that pin down the exact expansion rules. Input creation is untimed.
"""
import random

TARGET_MODULES = ['data_juicer.ops.mapper.expand_macro_mapper']

FIXTURES = [
    '\\documentclass{article}\n\\usepackage{microtype}\n\n'
    '% Attempt to make hyperref and algorithmic work together better:\n'
    '\\newcommand{\\theHalgorithm}{\\arabic{algorithm}}\n\\usepackage{amsmath}\n'
    '\\newcommand{\\cmark}{\\ding{51}\\xspace}%\n\\newcommand{\\xmark}{\\ding{55}\\xspace}%\n\n'
    '\\def \\alambic {\\includegraphics[height=1.52ex]{img/alembic-crop.pdf}\\xspace}\n\n'
    '\\newcommand\\binke[1]{{\\color{blue} \\footnote{\\color{blue}binke: #1}} }\n'
    '\\newcommand\\Zerocost{Zero-cost}\n\\newcommand\\imagenet{ImageNet}\n\n'
    '\\begin{document}\nThe wide \\alambic and \\theHalgorithm, \\cmark\\xmark.\n'
    '\\renewcommand{\\arraystretch}{1.2}\n\\end{document}\n',
    '\\newcommand{\\R}{\\mathbb{R}}\nLet $x \\in \\R$ and $y \\in \\R\\R',
]

EDGES = [
    '',
    'no macros here, only \\alpha and \\beta.',
    # a name that is a prefix of another name, and of ordinary words
    '\\newcommand{\\R}{\\mathbb{R}}\n\\newcommand{\\Rn}{\\R^n}\n\\def\\Rnm{\\Rn\\times\\R^m}\n'
    '$\\R \\Rn \\Rnm \\Rnmx \\R2 \\R_2 \\R\\Rn\\Rnm \\Re \\R',
    # later definitions expand inside earlier replacement text, not the reverse
    '\\def\\a{[\\b]}\n\\def\\b{<\\c>}\n\\def\\c{(\\a)}\nuse \\a, \\b, \\c.',
    '\\def\\c{(\\a)}\n\\def\\b{<\\c>}\n\\def\\a{[\\b]}\nuse \\a, \\b, \\c.',
    # self reference and mutual reference
    '\\newcommand{\\x}{\\x y}\n\\newcommand{\\y}{\\x\\y}\n\\x \\y \\x\\y',
    # redefinition: the last value wins, at the position of the first one
    '\\newcommand{\\v}{one}\n\\def\\w{\\v!}\n\\newcommand{\\v}{two}\n\\def\\v{three \\w}\n\\v \\w',
    '\\def\\w{W}\n\\newcommand{\\w}{N}\n\\w',
    # replacement text with characters special to regex templates
    '\\newcommand{\\g}{a\\1b\\g<0>c\\\\d$^.*+?()[]|\\n\\t}\n\\g and \\g.',
    '\\def\\q{\\g<name>\\0\\x41 \\u00e9 \\N{DASH}}\n\\q\\q',
    # non-ASCII and astral characters in values and around uses
    '\\newcommand{\\cafe}{café – 世界 😀}\n\\def\\tab{a\tb}\n«\\cafe» é\\cafe世 \\tab\\cafe',
    # starred form, spacing variants of \def, digits in names
    '\\newcommand*{\\st}{starred}\n\\def  \\sp  {spaced}\n\\def\\d1{digit}\n\\def\\1{one}\n'
    '\\st \\sp \\d1 \\d12 \\d1x \\1 \\11 \\1.',
    # forms that are not recognised as argument-free macros
    '\\newcommand{\\arg}[1]{#1}\n\\newcommand\\bare{bare}\n\\newcommand{\\cm}{c}%\n'
    '\\newcommand{\\under_score}{u}\n\\renewcommand{\\rn}{r}\n\\xnewcommand{\\xn}{x}\n'
    '\\newcommand{\\tr}{t} \n\\arg \\bare \\cm \\under_score \\rn \\xn \\tr',
    # nested braces, empty value, several definitions on one line, CRLF
    '\\newcommand{\\nb}{{\\bf x}_{i}}\n\\newcommand{\\em}{}\n'
    '\\newcommand{\\p}{P}\\newcommand{\\q}{Q}\n\\def\\cr{CR}\r\n\\nb|\\em|\\p|\\q|\\cr|',
    '\\def\\e{}\n\\def\\f{\\e}\n\\e\\f\\e \\ef \\f',
    # definition on the last line without newline, use before definition
    'before \\late\n\\newcommand{\\late}{L}',
    '\\def\\only{O}',
    # case sensitivity and uppercase/lowercase neighbours
    '\\def\\Ab{1}\n\\def\\aB{2}\n\\def\\AB{3}\n\\Ab \\aB \\AB \\ab \\Ab\\aB\\AB \\ABc \\AB-\\AB_\\AB{\\AB}',
    # value containing a brace close before end of line and percent signs
    '\\newcommand{\\br}{a}b}\n\\def\\pc{100\\%}\n\\br \\pc',
    # whitespace/newline variants after a use
    '\\def\\nl{N}\n\\nl\n\\nl\t\\nl \\nl\r\\nl\x00\\nl\u00a0\\nl\u0661\\nlé',
]


def _paper(rng, paper_index, num_newcommand, num_def, num_uses):
    macros, names = [], []
    for index in range(num_newcommand):
        name = f'nc{paper_index}x{index}'
        names.append(name)
        star = '*' if index % 7 == 3 else ''
        macros.append(f'\\newcommand{star}{{\\{name}}}{{\\mathbf{{expanded}} newcommand {index}}}')
    for index in range(num_def):
        name = f'df{paper_index}x{index}'
        # some definitions reference an earlier or a later macro
        ref = '\\' + rng.choice(names) if index % 5 == 0 and names else f'def {index}'
        names.append(name)
        macros.append(f'\\def\\{name}{{expanded {ref}}}')
    rng.shuffle(macros)
    names = names or ['alpha']
    body = []
    for index in range(num_uses):
        name = rng.choice(names)
        tail = rng.choice([' in the method.', '. Next', '\\' + rng.choice(names) + ' twice,',
                           'x is not a use;', '$ and \\alpha_{i}', '\n'])
        body.append(f'Term {index} refers to \\{name}{tail}')
    return ('\\documentclass{article}\n' + '\n'.join(macros)
            + '\n\\begin{document}\n' + ' '.join(body) + '\n\\end{document}\n')


def setup():
    global op
    from loguru import logger
    logger.remove()
    from data_juicer.ops.mapper.expand_macro_mapper import ExpandMacroMapper
    op = ExpandMacroMapper()
    run(make_inputs(0, split='dev'))


def make_inputs(seed, split='dev'):
    rng = random.Random(seed + (100000 if split == 'test' else 0))
    papers = [_paper(rng, i, 50, 20, 4000) for i in range(6)]
    papers += [_paper(rng, 100 + i, rng.randrange(0, 12), rng.randrange(0, 6), 300) for i in range(12)]
    texts = FIXTURES + EDGES + papers
    batches = [{'text': texts[i:i + 2], 'target': [str(i), None][:len(texts[i:i + 2])]}
               for i in range(0, len(texts), 2)]
    batches.append({'text': list(papers[:6]), 'id': list(range(6))})
    batches.append({'text': []})
    # inputs the operator rejects
    batches.append({'text': ['\\def\\a{b}\n\\a', None]})
    batches.append({'text': [b'\\def\\a{b}\n\\a']})
    batches.append({'text': [12]})
    batches.append({'other': ['\\def\\a{b}\n\\a']})
    batches.append({'text': ('\\def\\a{b}\n\\a',)})
    batches.append(None)
    return batches


def run(inputs):
    results = []
    for batch in inputs:
        # each call gets fresh containers: the operator writes into the batch
        if isinstance(batch, dict):
            batch = {key: (list(value) if isinstance(value, list) else value)
                     for key, value in batch.items()}
        try:
            out = op.process(batch)
            results.append(('return', out is batch, out, batch))
        except Exception as exc:
            results.append(('raise', type(exc).__module__, type(exc).__qualname__,
                            [repr(a) for a in exc.args], batch))
    return results


def normalize(out):
    def typed(value):
        kind = type(value)
        name = kind.__module__ + '.' + kind.__qualname__
        if kind is dict:
            return [name, [[typed(k), typed(v)] for k, v in value.items()]]
        if kind in (list, tuple):
            return [name, [typed(item) for item in value]]
        if kind is bytes:
            return [name, value.hex()]
        if value is None or kind in (str, int, bool, float):
            return [name, value]
        return [name, repr(value)]
    return typed(out)
