"""Quadrangle fusion: native regression geometries and a dense scene-text image."""
import numpy as np
TARGET_MODULES = ['ensemble_boxes.ensemble_boxes_wbf_quadrangle']

def setup():
    global quad
    import ensemble_boxes.ensemble_boxes_wbf_quadrangle as quad
    run(make_inputs(0))

def make_inputs(seed, split='dev'):
    rng = np.random.default_rng(seed + (100000 if split == 'test' else 0))
    boxes, scores, labels = [], [], []
    for model in range(4):
        centers = rng.uniform(.1, .9, (150, 2))
        sizes = rng.uniform([.02, .01], [.12, .05], (150, 2))
        vertices = centers[:, None, :] + sizes[:, None, :] * np.array([[-.5,-.5],[.5,-.5],[.5,.5],[-.5,.5]])
        vertices += rng.normal(0, .002, vertices.shape)
        vertices = np.clip(vertices, 0, 1)
        for v in vertices:
            rng.shuffle(v)
        boxes.append(vertices.reshape(150,8))
        scores.append(rng.uniform(.05,.99,150))
        labels.append(np.zeros(150, dtype=int))
    a = [.4,.45,.6,.45,.6,.55,.4,.55]
    b = [.42,.47,.62,.47,.62,.57,.42,.57]
    cases = [((boxes,scores,labels),{})]
    for conf in ['avg','max','box_and_model_avg','absent_model_aware_avg']:
        for overflow in (True,False):
            cases.append((([[a],[b]], [[.9],[.8]], [[0],[0]]),dict(weights=[1,1],iou_thr=.5,skip_box_thr=.0001,conf_type=conf,allows_overflow=overflow)))
    fixed = [.45,.40,.60,.55,.55,.60,.40,.45]
    for conf in ['avg','max','box_and_model_avg','absent_model_aware_avg']:
        for overflow in (True,False):
            cases.append((([[fixed]]*5,[[.8]]*5,[[0]]*5),dict(weights=[.2]*5,iou_thr=.4,conf_type=conf,allows_overflow=overflow)))
    from ensemble_boxes.ensemble_boxes_wbf_rotated import rotated_box_corners
    tilted = [[rotated_box_corners(.5,.5,.4,.2,angle).reshape(-1).tolist()] for angle in [2,-2]]
    for geometry in [tilted, [[a],[np.roll(np.array(a).reshape(4,2),2,axis=0).reshape(-1).tolist()]], [[[.05,.05,.15,.05,.15,.15,.05,.15]],[[.8,.8,.9,.8,.9,.9,.8,.9]]]]:
        cases.append(((geometry,[[.9],[.9]],[[0],[0]]),dict(weights=[1,1],iou_thr=.5,skip_box_thr=.0001)))
    axis = [[[.10,.10,.50,.50],[.11,.11,.51,.51],[.60,.60,.80,.80]],[[.59,.59,.79,.79],[.61,.61,.81,.81],[.80,.80,.90,.90]]]
    converted = [[[x,y,X,y,X,Y,x,Y] for x,y,X,Y in model] for model in axis]
    cases.append(((converted,[[.9,.8,.7],[.85,.75,.65]],[[1,1,1],[1,1,0]]),dict(weights=[2,1],iou_thr=.5,skip_box_thr=.0001,allows_overflow=True)))
    probes = [rng.normal(size=(4,2)) for _ in range(24)]
    probes += [np.zeros((4,2)),np.array([[0,0],[1,0],[1,1],[0,1]]),[0,1,2], ['bad']*8]
    return cases, probes

def run(inputs):
    cases, probes = inputs
    results = [quad.weighted_boxes_fusion_quadrangle(*args, **kwargs) for args,kwargs in cases]
    a = [.1,.1,.5,.1,.5,.5,.1,.5]
    for b in [[.15,.15,.55,.15,.55,.55,.15,.55],[.8,.8,.9,.8,.9,.9,.8,.9]]:
        results.append(quad.bb_intersection_over_union_quadrangle(a,b))
    d = .2 / np.sqrt(2)
    results.append(quad.bb_intersection_over_union_quadrangle([.4,.4,.6,.4,.6,.6,.4,.6],[.5,.5-d,.5+d,.5,.5,.5+d,.5-d,.5]))
    for probe in probes:
        try:
            results.append(('ok',quad.order_quadrangle(probe)))
        except Exception as exc:
            results.append(('error',type(exc).__module__,type(exc).__qualname__,str(exc)))
    return results

def normalize(out):
    if isinstance(out,np.ndarray):
        return ('array',str(out.dtype),list(out.shape),out.tolist())
    if isinstance(out,(tuple,list)):
        return (type(out).__name__,[normalize(v) for v in out])
    if isinstance(out,np.generic):
        return (type(out).__name__,out.item())
    return (type(out).__name__,out)
