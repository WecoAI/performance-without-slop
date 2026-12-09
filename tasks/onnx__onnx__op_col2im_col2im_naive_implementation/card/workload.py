"""Workload for onnx/onnx::col2im_naive_implementation.

Mirrors tests/python/reference_evaluator_test.py::TestReferenceEvaluator::test_conv_transpose_2d:
ConvTranspose models run through ReferenceEvaluator (which calls col2im_naive_implementation once
per output channel), plus a few variants (strides, dilations, asymmetric pads, auto_pad, 1D/3D)
and the Col2Im operator itself, including inputs that make the shape check raise.
"""
import gc
import random

TARGET_MODULES = ["onnx.reference.ops.op_col2im"]   # diagnostic only

# (name, X shape, W shape, attrs)
CONV_CASES = [
    ("test_conv_transpose_2d", (1, 3, 5, 4), (3, 1, 3, 3),
     dict(dilations=[1, 1], kernel_shape=[3, 3], output_padding=[0, 0], pads=[1, 1, 1, 1], strides=[1, 1])),
    ("nopad", (1, 2, 6, 5), (2, 2, 3, 3), dict()),
    ("strides", (2, 2, 5, 5), (2, 2, 3, 3), dict(strides=[2, 2], pads=[1, 0, 1, 2])),
    ("dilations", (1, 2, 6, 6), (2, 1, 2, 2), dict(dilations=[2, 2], pads=[0, 1, 1, 0])),
    ("same_upper", (1, 1, 4, 4), (1, 2, 3, 3), dict(auto_pad="SAME_UPPER", strides=[2, 2])),
    ("same_lower", (1, 1, 3, 5), (1, 2, 3, 2), dict(auto_pad="SAME_LOWER", strides=[2, 1])),
    ("conv1d", (1, 2, 12), (2, 3, 3), dict(strides=[2], pads=[1, 1])),
    ("conv3d", (1, 1, 3, 4, 3), (1, 2, 3, 2, 2), dict(pads=[1, 0, 0, 0, 1, 1])),
]

# (name, data shape, image_shape, block_shape, attrs)
COL2IM_CASES = [
    ("col2im_basic", (1, 5, 5), [5, 5], [1, 5], dict()),
    ("col2im_bigger", (1, 27, 64), [8, 8], [3, 3], dict(pads=[1, 1, 1, 1])),
    ("col2im_pads", (1, 18, 12), [4, 3], [3, 3], dict(pads=[1, 1, 1, 1])),
    ("col2im_strides_dil", (2, 8, 4), [5, 5], [2, 2], dict(strides=[2, 2], dilations=[2, 2], pads=[0, 0, 0, 0])),
    ("col2im_3d", (1, 8, 36), [3, 4, 3], [2, 2, 2], dict(pads=[0, 1, 0, 1, 0, 1])),
    ("col2im_bad_blocks", (1, 9, 7), [4, 3], [3, 3], dict(pads=[1, 1, 1, 1])),
    ("col2im_bad_kernel", (1, 3, 9), [5, 5], [3, 3], dict(pads=[1, 1, 1, 1])),
]

REPEAT = 4


def _conv_model(name, xs, ws, attrs):
    from onnx import TensorProto
    from onnx.helper import make_graph, make_model, make_node, make_opsetid, make_tensor_value_info
    nd = len(xs)
    X = make_tensor_value_info("X", TensorProto.FLOAT, [None] * nd)
    W = make_tensor_value_info("W", TensorProto.FLOAT, [None] * nd)
    B = make_tensor_value_info("B", TensorProto.FLOAT, [None])
    Y = make_tensor_value_info("Y", TensorProto.FLOAT, [None] * nd)
    node = make_node("ConvTranspose", ["X", "W", "B"], ["Y"], **attrs)
    graph = make_graph([node], name, [X, W, B], [Y])
    return make_model(graph, opset_imports=[make_opsetid("", 16)])




def setup():
    global ReferenceEvaluator, np, SESSIONS
    import numpy as np
    from onnx import TensorProto
    from onnx.helper import make_graph, make_model, make_node, make_opsetid, make_tensor_value_info
    from onnx.reference import ReferenceEvaluator

    SESSIONS = {}
    for name, xs, ws, attrs in CONV_CASES:
        SESSIONS[name] = ReferenceEvaluator(_conv_model(name, xs, ws, attrs))
    for name, ds, img, blk, attrs in COL2IM_CASES:
        for tname, elem in (("f", TensorProto.FLOAT), ("i", TensorProto.INT32)):
            node = make_node("Col2Im", ["X", "S", "B"], ["Y"], **attrs)
            graph = make_graph(
                [node], name,
                [make_tensor_value_info("X", elem, [None, None, None]),
                 make_tensor_value_info("S", TensorProto.INT64, [None]),
                 make_tensor_value_info("B", TensorProto.INT64, [None])],
                [make_tensor_value_info("Y", elem, None)])
            SESSIONS[name + "_" + tname] = ReferenceEvaluator(make_model(graph, opset_imports=[make_opsetid("", 18)]))
    run(make_inputs(0, split="dev"))
    gc.collect()
    gc.disable()   # timeit-style: keep random gen-2 collections out of the timed region


def make_inputs(seed, split="dev"):
    import numpy as np
    r = np.random.default_rng(seed if split == "dev" else seed + 100_000)
    items = []
    for _ in range(REPEAT):
        for name, xs, ws, attrs in CONV_CASES:
            # test_conv_transpose_2d feeds (arange) plus random float32 data that
            # makes the float accumulation order observable.
            feeds = {
                "X": r.standard_normal(xs).astype(np.float32),
                "W": r.standard_normal(ws).astype(np.float32),
                "B": r.standard_normal(ws[1]).astype(np.float32),
            }
            items.append((name, feeds))
        for name, ds, img, blk, attrs in COL2IM_CASES:
            S = np.array(img, dtype=np.int64)
            Bk = np.array(blk, dtype=np.int64)
            items.append((name + "_f", {"X": r.standard_normal(ds).astype(np.float32), "S": S, "B": Bk}))
            items.append((name + "_i", {"X": r.integers(-50, 50, ds).astype(np.int32), "S": S, "B": Bk}))
    xs, ws = CONV_CASES[0][1], CONV_CASES[0][2]
    items.append(("test_conv_transpose_2d", {
        "X": np.arange(np.prod(xs)).reshape(xs).astype(np.float32),
        "W": np.arange(np.prod(ws)).reshape(ws).astype(np.float32),
        "B": np.array([0, 0, 0, 0], dtype=np.float32)}))
    return items


def run(inputs):
    out = []
    for name, feeds in inputs:
        try:
            out.append(("ok", SESSIONS[name].run(None, feeds)))
        except Exception as e:   # production behaviour on invalid shapes
            e.__traceback__ = None
            out.append(("err", e))
    return out


def normalize(out):
    res = []
    for status, val in out:
        if status == "err":
            res.append(["err", type(val).__name__, repr(val.args)])
            continue
        res.append(["ok", [[type(a).__name__, str(a.dtype), list(a.shape), a.tobytes().hex()] for a in val]])
    return res
