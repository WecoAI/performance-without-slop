"""Public Soft-NMS on ensemble images, plus regression and boundary cases.

The four main images use four models with 800 detections each (the size of the
merged PR's benchmark). As in benchmark_coco/run_benchmark_coco.py, the models
look at the same picture, so most boxes sit on shared objects and the rest are
background. Small cases mirror tests/test_bbox.py and exercise selection semantics.
"""
import copy
import numpy as np

TARGET_MODULES = ['ensemble_boxes.ensemble_boxes_nms']

def setup():
    global soft_nms
    from ensemble_boxes import soft_nms
    run(make_inputs(0))

def ensemble_image(rng, dtype):
    # 60 objects seen by all four models; 15% of each model's boxes are background.
    # Every image has the same mix of object sizes (4% to 50% of the picture, placed
    # at random), so the amount of overlap changes little from seed to seed.
    centers = rng.uniform(.1, .9, (60, 2))
    sides = np.exp(rng.permuted(np.tile(np.linspace(np.log(.04), np.log(.5), 60), (2, 1)), axis=1)).T
    boxes, scores, labels = [], [], []
    for _ in range(4):
        obj = rng.integers(0, 60, 800)
        c = centers[obj] + rng.normal(0, .08, (800, 2)) * sides[obj]
        s = sides[obj] * rng.uniform(.8, 1.25, (800, 2))
        background = rng.random(800) < .15
        c[background] = rng.uniform(.05, .95, (800, 2))[background]
        s[background] = rng.uniform(.02, .12, (800, 2))[background]
        boxes.append(np.clip(np.column_stack((c - s/2, c + s/2)), 0, 1).astype(dtype))
        scores.append(rng.uniform(.05, .99, 800).astype(dtype))
        labels.append(np.ones(800, dtype=np.int64))
    return boxes, scores, labels

def make_inputs(seed, split='dev'):
    rng = np.random.default_rng(seed + (100000 if split == 'test' else 0))
    cases = []
    for method in (2, 1):
        cases.append(ensemble_image(rng, np.float64) + (dict(method=method),))
        # float32 arrays and model weights, as run_benchmark_coco.py passes them
        cases.append(ensemble_image(rng, np.float32) + (dict(method=method, weights=[2, 1, 3, 2]),))
    shift = rng.uniform(0, .05)  # the small cases move with the seed, so no call repeats
    overlap = [(np.array([[.1, .1, .4, .4], [.12, .1, .42, .4]]) + shift).tolist()]
    separate = [(np.array([[.1, .1, .2, .2], [.5, .5, .8, .8]]) + shift).tolist()]
    for method in (1, 2, 0):
        for b in (overlap, separate):
            cases.append((b, [[.9, .8]], [[1, 1]], dict(method=method)))
        cases.append(([[], []], [[], []], [[], []], dict(method=method, weights=[2, 1])))
        cases.append(([[], (np.array([[.04, .56, .84, .92]]) + shift).tolist()], [[], [.5]], [[], [1]], dict(method=method, weights=[2, 1])))
        # Ties, score cutoff equality, multiple labels, and model weighting.
        b = np.array([[.1,.1,.4,.4], [.1,.1,.4,.4], [.6,.6,.9,.9], [.11,.1,.41,.4]]) + shift
        for dtype in (np.float32, np.float64):
            cases.append(([b.astype(dtype), b[::-1].astype(dtype)],
                          [np.array([.8,.8,.001,.9], dtype=dtype)]*2,
                          [[0,0,1,0], [0,1,0,0]],
                          dict(method=method, weights=[1, 3], thresh=.001, sigma=.3)))
    # Vary density, ordering, class grouping and cutoffs on moderate images.
    for method in (1, 2):
        xy = rng.uniform(.1, .4, (64, 2))
        b = np.column_stack((xy, xy + rng.uniform(.1, .5, (64, 2))))
        cases.append(([b], [rng.choice([0., .001, .2, .8], 64)],
                      [rng.integers(0, 3, 64)], dict(method=method, iou_thr=.3, thresh=.05, sigma=.7)))
    return cases

def run(inputs):
    results = []
    for boxes, scores, labels, options in inputs:
        args = copy.deepcopy((boxes, scores, labels))
        try:
            result = ('return', soft_nms(*args, **options))
        except Exception as exc:
            result = ('exception', type(exc).__module__, type(exc).__qualname__, str(exc))
        results.append((result, args))
    return results

def normalize(out):
    if isinstance(out, np.ndarray):
        return ('ndarray', str(out.dtype), list(out.shape), out.tolist())
    if isinstance(out, np.generic):
        return ('numpy_scalar', str(out.dtype), out.item())
    if isinstance(out, (tuple, list)):
        return (type(out).__name__, [normalize(x) for x in out])
    return (type(out).__name__, out)
