"""Production parse_location workload from TestLocationParser.test_location_parser.

The 33 upstream inputs and flags are preserved verbatim. Additional seeded
cases cover no matches, alias suffix suppression, repeated names, ordering,
and errors. Imports and lazy dictionary initialization are outside timing.
"""
import random

TARGET_MODULES = ["jionlp.gadget.location_parser"]

BENCHMARK_CASES = [('柳州地区忻城县', False, True),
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
 ('台湾省屏东县屏东市太原1路84号', False, True)]

EDGE_TEXTS = (
    "", "这里没有行政地名", "123456 ASCII", "上海市嘉定区太原路99号",
    "重庆路", "重庆大街", "重庆街", "重庆重庆路", "重庆路重庆",
    "北京路上海街天津大街", "青海西宁", "海南大学", "海南藏族自治州",
    "成都和西安是西部大开发先锋城市。", "鼓楼区", "高新区", "市辖区",
    "吉林吉林", "湖南湘潭湘潭", "湖南长沙县长沙市", "北京北京市海淀区",
    "香港香港特别行政区九龙城区", "【loc_alias】路重庆", "【loc_alias】重庆",
    "湖北省襄樊市", "柳州地区忻城县", "成都市新津县", "内蒙古科尔沁左翼后旗",
    "太原路太原市", "台湾省屏东县", "新疆巴音郭楞蒙古自治州库尔勒市",
)


def setup():
    global target
    import jionlp
    target = jionlp.parse_location
    # Populate both the basic and detailed dictionaries just as the benchmark does.
    run(BENCHMARK_CASES)


def make_inputs(seed, split="dev"):
    rng = random.Random(seed)
    cases = list(BENCHMARK_CASES)
    cases.extend((text, bool(rng.getrandbits(1)), bool(rng.getrandbits(1)))
                 for text in EDGE_TEXTS)
    # Vary details and prefixes without substituting another parsing algorithm.
    for text, town, change in rng.sample(BENCHMARK_CASES, 8):
        cases.append((rng.choice(("地址：", "", "收件地址 ")) + text
                      + str(rng.randrange(1, 999)) + "号", town, change))
    cases.extend(((None, False, True), (123, False, False), ([], True, True)))
    # Revisiting the same addresses exercises the mutable administrative rows.
    cases.extend(cases[:4])
    return cases


def run(inputs):
    results = []
    for text, town, change in inputs:
        try:
            result = target(text, town_village=town, change2new=change)
        except Exception as exc:
            results.append(("exception", type(exc).__module__,
                            type(exc).__qualname__, exc.args, str(exc)))
        else:
            results.append(("return", result))
    return results


def normalize(out):
    """Tag types recursively and preserve sequence and dictionary insertion order."""
    kind = type(out)
    tag = kind.__module__ + "." + kind.__qualname__
    if kind is dict:
        return [tag, [[normalize(key), normalize(value)] for key, value in out.items()]]
    if kind in (list, tuple):
        return [tag, [normalize(value) for value in out]]
    if out is None or kind in (str, bool, int, float):
        return [tag, out]
    raise TypeError("Unexpected observable output type: " + tag)
