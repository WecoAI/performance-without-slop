"""Workload for dongrixinyu/JioNLP::china_location_loader.

Mirrors test/test_location_parser.py::TestLocationParser::test_location_parser: a fresh
LocationParser (the object behind jio.parse_location) parses the repository test addresses.
Every rotation starts with a town_village=False case (as the repo test does), so the first
call loads the 3-level dictionary and the first town_village=True call loads the 5-level
dictionary, both via china_location_loader. In addition, china_location_loader is called
directly with detail=False and detail=True and both returned dicts are digested in full."""
import hashlib
import json

TARGET_MODULES = ["jionlp.dictionary.dictionary_loader"]   # diagnostic only

CASES = [
    ('柳州地区忻城县', False, True),
    ('台湾省台北市', False, True),
    ('湖北省襄樊市小水街222号', False, True),
    ('老河口市天气', True, True),
    ('河北区', True, True),
    ('湘潭城塘社区', True, True),
    ('湘潭县城塘社区', True, True),
    ('云南省红河哈尼族彝族自治州元阳县黄茅岭乡', True, True),
    ('吉林省吉林市小皇村', True, True),
    ('重庆解放碑', True, True),
    ('湖南湘潭城塘社区', True, True),
    ('湖南湘潭市湘潭县城塘社区', True, True),
    ('西湖区蒋村花园小区管局农贸市场', True, True),
    ('山西长治潞州区山禾路2号', False, False),
    ('青海西宁', False, False),
    ('东兴市北仑大道59号', True, False),
    ('北海市重庆路其仓11号', True, False),
    ('海南藏族自治州', True, False),
    ('西安交通大学', True, False),
    ('河北省秦皇岛市经济技术开发区', True, False),
    ('江西南昌市新建区松湖镇江西省南昌市新建区松湖镇松湖中心小学', True, True),
    ('湖南省长沙市', True, False),
    ('香港九龙半岛清水湾香港科技大学', False, False),
    ('莱芜', False, False),
    ('成都市新津县金华镇清云北路2号（四川新津工业园）', False, False),
    ('青岛市市南区香港中路18号', False, False),
    ('石首市笔架山办事处建设路香港城西街', False, False),
    ('新疆巴音郭楞', False, False),
    ('内蒙古自治区通辽市科尔沁左翼后旗甘蓝子街98号', True, True),
    ('内蒙古自治区通辽市科尔沁甘蓝子街98号', True, True),
    ('内蒙古通辽市科尔沁左翼后旗', True, True),
    ('库尔勒市祥和镇', False, True),
    ('台湾省屏东县屏东市太原1路84号', False, True),
]


def setup():
    global LocationParser, china_location_loader
    from jionlp.gadget.location_parser import LocationParser
    from jionlp.dictionary.dictionary_loader import china_location_loader
    run(make_inputs(0, split="dev"))              # warm page cache / imports outside the timed region


def make_inputs(seed, split="dev"):
    # Rotate the repo test cases by seed, always starting at a town_village=False case so the
    # parser loads the 3-level dictionary first and the 5-level one later (as in the repo test).
    starts = [i for i, c in enumerate(CASES) if not c[1]]
    k = starts[(seed if split == "dev" else seed + 100_000) % len(starts)]
    return CASES[k:] + CASES[:k]


def run(inputs):
    loc3 = china_location_loader(detail=False)   # default path (id_card_parser, location_recognizer, ...)
    loc5 = china_location_loader(detail=True)
    parser = LocationParser()                     # fresh production object, as on first jio.parse_location use
    results = []
    for text, town_village, change2new in inputs:
        try:
            results.append(parser(text, town_village=town_village, change2new=change2new))
        except Exception as e:                    # noqa: BLE001
            results.append(("__exc__", type(e).__name__, str(e)))
    return results, parser, loc3, loc5


def _digest(obj):
    s = json.dumps(obj, ensure_ascii=False, sort_keys=False, default=repr)
    return [len(s), hashlib.sha256(s.encode("utf-8")).hexdigest()]


def normalize(out):
    results, parser, loc3, loc5 = out
    norm = []
    for r in results:
        if isinstance(r, tuple):
            norm.append(list(r))
        else:
            norm.append([[k, repr(v)] for k, v in r.items()])   # keys, order, values and types
    return {
        "results": norm,
        # full loader return values: keys, insertion order, values incl. str vs list _alias
        "loader_detail_false": _digest(loc3),
        "loader_detail_true": _digest(loc5),
        # parser state built from china_location_loader output (all levels, insertion order)
        "admin_map": _digest(parser.administrative_map_list),
        "town_village": _digest(parser.town_village_dict),
        "old2new": _digest(parser.old2new_loc_map),
    }
