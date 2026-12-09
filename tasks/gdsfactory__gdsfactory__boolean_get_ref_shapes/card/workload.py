"""Boolean subtraction of native-test boxes and realistic fill arrays."""
import random

TARGET_MODULES = ['gdsfactory.boolean']

def setup():
    global gf, get_ref_shapes
    import gdsfactory as gf
    from gdsfactory.boolean import get_ref_shapes
    gf.gpdk.PDK.activate()
    run(make_inputs(0))

def make_inputs(seed, split='dev'):
    return seed

def build_geometry(seed):
    rng = random.Random(seed)
    cases = []
    # Exact geometry and layers from test_boolean_array, then a via/fill field.
    for n, size, pitch, extent in [(3, 100, 200, 500), (160, 2, 4, 640)]:
        a = gf.Component()
        a.shapes(a.kcl.layer(1, 0)).insert(gf.kdb.DBox(0, 0, extent, extent))
        b = gf.Component()
        b.shapes(b.kcl.layer(2, 0)).insert(gf.kdb.DBox(0, 0, size, size))
        parent = gf.Component()
        ar = parent << a
        br = parent.add_ref(b, columns=n, rows=n, column_pitch=pitch, row_pitch=pitch)
        if n > 3:
            br.move((rng.randint(1, 8), rng.randint(-4, 0)))
        cases.append((parent, ar, br, 'not'))
    # Small semantic cases cover hierarchy, holes, transforms, missing layers,
    # multiple polygons, non-array instances, and overlapping array members.
    refs = []
    for i in range(8):
        leaf = gf.Component()
        leaf.add_polygon([(0,0),(3,0),(3,1),(1,2),(0,2)], layer=(2,0))
        leaf.add_polygon([(5,0),(7,0),(7,2),(5,2)], layer=(2,0))
        nested = gf.Component()
        child = nested << leaf
        child.rotate(90)
        child.move((2,3))
        parent = gf.Component()
        ref = parent.add_ref(nested, columns=1 if i == 0 else 2+i%3,
                             rows=1 if i == 0 else 3, column_pitch=2+i, row_pitch=4)
        ref.rotate([0,90,37,180][i%4])
        if i%2:
            ref.mirror_x()
        ref.move((rng.randint(-10,10), rng.randint(-10,10)))
        refs.append((parent, ref, gf.get_layer((9,0) if i == 7 else (2,0))))
    return cases, refs

def run(inputs):
    cases, refs = build_geometry(inputs)
    components = [gf.boolean(a,b,operation=op,layer1=(1,0),layer2=(2,0),layer=(1,0))
                  for _,a,b,op in cases]
    regions = [get_ref_shapes(ref, layer) for _,ref,layer in refs]
    return components, regions

def polygon(p):
    return {'type':type(p).__name__, 'hull':[(v.x,v.y) for v in p.each_point_hull()],
            'holes':[[(v.x,v.y) for v in p.each_point_hole(i)] for i in range(p.holes())]}

def region(r):
    return {'type':type(r).__name__, 'count':r.count(), 'area':r.area(),
            'bbox':r.bbox().to_s(), 'merged':r.is_merged(),
            'polygons':[polygon(p) for p in r.each()]}

def normalize(out):
    components, regions = out
    return {'components':[{'type':type(c).__name__, 'dbu':c.kcl.dbu,
                           'ports':len(c.ports), 'instances':len(c.insts),
                           'layers':[(tuple(layer),region(gf.kdb.Region(c.begin_shapes_rec(gf.get_layer(layer)))))
                                     for layer in c.layers]}
                          for c in components],
            'regions':[region(r) for r in regions]}
