"""Full image fusion, plus confidence modes and edge cases from tests/test_bbox.py."""
import contextlib
import io
import warnings
import numpy as np
TARGET_MODULES = ['ensemble_boxes.ensemble_boxes_wbf']

def setup():
    global target
    from ensemble_boxes.ensemble_boxes_wbf import weighted_boxes_fusion as target
    run(make_inputs(0))

def make_inputs(seed, split='dev'):
    rng = np.random.default_rng(seed + (100000 if split == 'test' else 0))
    boxes, scores, labels = [], [], []
    for model in range(4):
        center = rng.uniform(.05, .95, (800, 2))
        radius = rng.uniform(.01, .06, (800, 2))
        boxes.append(np.clip(np.column_stack((center-radius, center+radius)), 0, 1))
        scores.append(rng.uniform(.05, .99, 800))
        labels.append(np.zeros(800, dtype=int))
    cases = [(boxes, scores, labels, {})]
    b = [[[.1,.1,.5,.5],[.11,.11,.51,.51],[.6,.6,.8,.8]],
         [[.59,.59,.79,.79],[.61,.61,.81,.81],[.8,.8,.9,.9]]]
    for mode in ('avg','max','box_and_model_avg','absent_model_aware_avg'):
        for overflow in (True, False):
            kw = dict(weights=[2,1], iou_thr=.5, skip_box_thr=.0001,
                      conf_type=mode, allows_overflow=overflow)
            cases.append((b, [[.9,.8,.7],[.85,.75,.65]], [[1,1,1],[1,1,0]], kw))
            cases.append(([[[0.,0.,.1,.1]]] * 5, [[.8]] * 5, [[0]] * 5,
                          dict(weights=[.2]*5, iou_thr=.4, conf_type=mode, allows_overflow=overflow)))
    for threshold in (0., .5, 1., -1.):
        cases.append(([[[.1,.1,.4,.4],[.1,.1,.4,.4],[.6,.6,.9,.9]]],
                      [[.9,.9,.8]], [[0,0,1]], dict(iou_thr=threshold)))
    cases.extend([([[],[]],[[],[]],[[],[]],{}),
                  ([[[.2,.2,.2,.5]]],[[.9]],[[1]],{}),
                  ([[[.1,.1,.2,.2]],[[.1,.1,.2,.2]]],[[.9],[.8]],[[0],[0]],dict(weights=[1,2],conf_type='max'))])
    return cases

def run(inputs):
    results = []
    for boxes, scores, labels, kwargs in inputs:
        stdout = io.StringIO()
        with warnings.catch_warnings(record=True) as caught, contextlib.redirect_stdout(stdout):
            warnings.simplefilter('always')
            try:
                result = ('return', target(boxes, scores, labels, **kwargs))
            except (Exception, SystemExit) as exc:
                result = ('exception', type(exc).__module__, type(exc).__qualname__, str(exc))
        results.append((result, stdout.getvalue(), [(type(w.message).__name__, str(w.message)) for w in caught]))
    return results

def normalize(out):
    if isinstance(out, np.ndarray):
        return ('ndarray', str(out.dtype), list(out.shape), out.tolist())
    if isinstance(out, (tuple, list)):
        return (type(out).__name__, [normalize(x) for x in out])
    if isinstance(out, np.generic):
        return (str(out.dtype), out.item())
    return out
