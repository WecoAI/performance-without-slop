"""MO export: native test fixtures plus an application-sized 6000-message catalog with varied msgids."""
import ast
import random
from io import BytesIO
from pathlib import Path

TARGET_MODULES = ["translate.storage.mo"]

# Words for generated msgids. The catalog draws from many words so sorted
# neighbouring msgids share only short prefixes, as in real .po files.
VOCAB = """
about above access account action active add added address after again all allow already also always an and any
app application apply are archive as ask at attach attachment author available back background backup bar be before
below block bold border both browse button by cache calendar call can cancel cannot change changed channel chat check
choose clear click clipboard close code collapse color column comment complete configure confirm connect connection
contact contains content continue copy could create created current custom cut data date default delete deleted
description details device dialog directory disable disabled disk display do document does done download draft drag
drop edit editor email empty enable enabled enter entry error event every existing exit expand export failed field
file files filter find first folder font for format found from full general go group have header help here hidden
history home if image import in include information insert install invalid is it item items keyboard label language
last layout left line link list load loading local location lock log login manage mark menu merge message missing
mode modified more move must name network never new next no none not note notification now number of off on online
only open option options or order other output page password paste path pause permission please plugin preferences
preview previous print private profile project properties public publish quit read ready recent record redo refresh
remove rename replace report required reset restart restore result results right row run save saved search section
select selected selection send server session set settings share should show sign size skip sort source start status
stop storage sync system tab table template text that the theme this time title to tool toolbar try type undo unknown
update upload use user value version view visible wait warning was when will window with without word workspace
would write wrong you your zoom
""".split()
PLACEHOLDERS = ['%s', '%d', '%(name)s', '{count}', '{0}', '"%s"']
CONTEXTS = ['menu', 'toolbar', 'button', 'dialog title', 'tooltip', 'status bar', 'verb', 'noun', 'settings page', 'shortcut']

def setup():
    global mo, multistring, fixtures
    from translate.storage import mo
    from translate.misc.multistring import multistring
    # Read literal native fixtures without importing pytest or its test helpers.
    tree = ast.parse((Path(mo.__file__).parents[2] / 'tests/translate/storage/test_mo.py').read_text())
    fixtures = next(ast.literal_eval(n.value) for n in tree.body
                    if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'mosources' for t in n.targets))


def make_inputs(seed, split='dev'):
    rng = random.Random(seed)
    stores = [mo.mofile(raw) for raw in fixtures]
    stores.append(mo.mofile())
    store = mo.mofile()
    header = store.addsourceunit('')
    header.target = 'Project-Id-Version: editor\nPOT-Creation-Date: 2020-01-01\nContent-Type: text/plain; charset=UTF-8\n'
    order = list(range(6000))
    rng.shuffle(order)
    seen = set()

    def msgid():
        # Unique msgids of mixed shape, like a real application catalog: short
        # labels, one-line messages and longer help texts, some with placeholders.
        # The mix gives about the msgid lengths of real catalogs (vim, apt, dpkg,
        # fwupd, libapt-pkg, llm-subtrans: mean 41 bytes, median 35, p90 64).
        while True:
            kind = rng.random()
            if kind < 0.25:
                text = ' '.join(rng.choice(VOCAB) for _ in range(rng.randint(1, 3))).title() + rng.choice(['', '', '', ':', '...'])
            elif kind < 0.92:
                words = [rng.choice(VOCAB) for _ in range(rng.randint(3, 9))]
                if rng.random() < 0.3:
                    words.insert(rng.randrange(len(words) + 1), rng.choice(PLACEHOLDERS))
                text = ' '.join(words).capitalize() + rng.choice(['.', '.', '', '?', '!'])
            else:
                text = ' '.join(' '.join(rng.choice(VOCAB) for _ in range(rng.randint(5, 10))).capitalize() + '.'
                                for _ in range(rng.randint(2, 3)))
            if text not in seen:
                seen.add(text)
                return text

    for i in order:
        unit = store.addsourceunit(msgid())
        unit.target = f'Traduction du message numéro {i}, révision {seed}.' if i % 55 else ''
        if i % 40 == 0:
            noun = msgid().lower()
            unit.source = multistring([f'One {noun}', f'%d {noun}'])
            unit.target = multistring(['Un élément', '%d éléments'])
        if i % 20 == 0:
            unit.setcontext(rng.choice(CONTEXTS))
        if i % 101 == 0:
            unit.msgidcomments = ['_: Label\n']
    stores.append(store)
    edge = mo.mofile()
    for source, target in [('same', 'first'), ('same', 'last'), ('blank', ''), ('日本語', 'é†'), ('nul\0suffix', 'embedded\0value')]:
        unit = mo.mounit(source)
        unit.target = target
        edge.addunit(unit)
    stores.append(edge)
    invalid = mo.mofile()
    unit = invalid.addsourceunit('invalid surrogate')
    unit.target = '\ud800'
    stores.append(invalid)
    return stores


class Output(BytesIO):
    def __init__(self):
        super().__init__()
        self.writes = []
    def write(self, value):
        self.writes.append((type(value).__module__, type(value).__qualname__, bytes(value)))
        return super().write(value)


def run(inputs):
    results = []
    for store in inputs:
        out = Output()
        try:
            result = store.serialize(out)
            outcome = ('return', type(result).__module__, type(result).__qualname__, result)
        except Exception as exc:
            outcome = ('exception', type(exc).__module__, type(exc).__qualname__, str(exc), repr(exc.args))
        results.append((outcome, out.getvalue(), out.tell(), out.closed, out.writes))
    return results


def normalize(out):
    def encode(value):
        if isinstance(value, bytes):
            return ['bytes', value.hex()]
        if isinstance(value, (list, tuple)):
            return [type(value).__name__, [encode(item) for item in value]]
        return [type(value).__name__, value]
    return encode(out)
