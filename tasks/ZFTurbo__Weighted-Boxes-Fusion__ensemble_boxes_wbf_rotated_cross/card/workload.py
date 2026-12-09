"""Rotated WBF benchmark, plus seeded geometry cases through the same entry point."""
import contextlib
import io
import random
import warnings

import numpy as np

TARGET_MODULES = ['ensemble_boxes.ensemble_boxes_wbf_rotated']


def setup():
    global target
    from ensemble_boxes.ensemble_boxes_wbf_rotated import weighted_boxes_fusion_rotated
    target = weighted_boxes_fusion_rotated
    run(make_inputs(0))


def make_inputs(seed, split='dev'):
    rng = random.Random(seed + (100000 if split == 'test' else 0))
    cases = []
    # Exact production calls from test_simple_case_for_all_methods_rotated.
    for conf_type in ['avg', 'max', 'box_and_model_avg', 'absent_model_aware_avg']:
        for overflow in [True, False]:
            cases.append(dict(
                boxes_list=[[[0.5, 0.5, 0.2, 0.1, 15.0]] for _ in range(5)],
                scores_list=[[0.8] for _ in range(5)], labels_list=[[0] for _ in range(5)],
                weights=[0.2] * 5, iou_thr=0.4, skip_box_thr=0.,
                conf_type=conf_type, allows_overflow=overflow))
    # Same fusion path with containment, intersections, disjoint boxes, angle
    # wraparound, multiple labels, thin/large boxes and unequal model weights.
    for k, angle in enumerate([0., 45., 89., -89., 15.5, -33.3, 90., 175.]):
        boxes, scores, labels = [], [], []
        for model in range(3):
            shift = (model - 1) * 0.012
            boxes.append([
                [0.5 + shift, 0.5 - shift, 0.28, 0.14, angle + rng.uniform(-4, 4)],
                [0.5, 0.5, 0.12, 0.08, angle],
                [0.12 + shift, 0.13, 0.06, 0.03, angle + 90],
                [0.5, 0.5, 1.1 if k % 2 else 0.24, 0.015, angle + model * 30],
            ])
            scores.append([0.9 - model * 0.07, 0.6, 0.7, 0.55])
            labels.append([0, 0, 1, 0])
        cases.append(dict(boxes_list=boxes, scores_list=scores, labels_list=labels,
                          weights=[1., 2., 0.5], iou_thr=[0., 0.3, 0.7, 0.99][k % 4],
                          conf_type=['avg', 'max', 'box_and_model_avg', 'absent_model_aware_avg'][k % 4],
                          allows_overflow=bool(k % 2), skip_box_thr=0.))
    cases.append(dict(boxes_list=[[], []], scores_list=[[], []], labels_list=[[], []]))
    return cases


def run(inputs):
    results = []
    for case in inputs:
        stream = io.StringIO()
        with warnings.catch_warnings(record=True) as caught, contextlib.redirect_stdout(stream):
            warnings.simplefilter('always')
            try:
                value = target(**case)
                outcome = ('return', value)
            except (Exception, SystemExit) as error:
                outcome = ('raise', type(error).__module__, type(error).__qualname__, error.args, str(error))
        results.append((outcome, stream.getvalue(),
                        [(type(w.message).__module__, type(w.message).__qualname__, str(w.message)) for w in caught]))
    return results


def normalize(out):
    """Lossless values, dtype, shape, container types, order and exceptions."""
    if isinstance(out, np.ndarray):
        return {'type': type(out).__module__ + '.' + type(out).__qualname__,
                'dtype': out.dtype.str, 'shape': list(out.shape),
                'values': normalize(out.tolist())}
    if isinstance(out, np.generic):
        return {'type': type(out).__module__ + '.' + type(out).__qualname__, 'value': normalize(out.item())}
    if isinstance(out, (tuple, list)):
        return {'type': type(out).__name__, 'items': [normalize(v) for v in out]}
    if isinstance(out, float):
        return {'type': 'float', 'value': out.hex()}
    if out is None or isinstance(out, (str, int, bool)):
        return {'type': type(out).__name__, 'value': out}
    raise TypeError('Unexpected output type: ' + str(type(out)))
