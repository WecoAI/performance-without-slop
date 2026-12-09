"""Workload for mikedh/trimesh::curvature.discrete_mean_curvature_measure.

Mean-curvature measures at many query points on meshes (as in the repository's curvature tests and docs):
subdivided icospheres, capsules and a noisy, non-convex blob, with query points sampled on and near the surface
and a few radii. The mesh caches the r-tree and face-adjacency data in make_inputs, so the timed region is the
per-point query. Output: the curvature values (compared with a tight relative tolerance).
"""
import random

import numpy as np

TARGET_MODULES = ["trimesh.curvature"]


def setup():
    global trimesh, curvature
    import trimesh
    from trimesh import curvature
    run(make_inputs(0))


def _warm(mesh):
    mesh.face_adjacency_tree, mesh.face_adjacency_edges, mesh.face_adjacency_angles, mesh.face_adjacency_convex
    return mesh


def make_inputs(seed):
    r = random.Random(seed)
    rng = np.random.default_rng(seed)
    # Fixed composition per seed (sizes, counts, radius factors) so every timed pair does the same shape of work.
    meshes = [trimesh.creation.icosphere(subdivisions=3, radius=r.uniform(0.5, 2.0)),
              trimesh.creation.icosphere(subdivisions=4, radius=r.uniform(0.5, 2.0)),
              trimesh.creation.capsule(height=r.uniform(1, 3), radius=r.uniform(0.3, 1.0), count=[24, 24])]
    blob = trimesh.creation.icosphere(subdivisions=3)
    blob.vertices = blob.vertices * (1 + 0.15 * rng.standard_normal((len(blob.vertices), 1)))
    meshes.append(blob)
    cases = []
    for m, factor in zip(meshes, (0.05, 0.1, 0.1, 0.2)):
        _warm(m)
        n = 300
        pts = m.vertices[rng.integers(0, len(m.vertices), n)] + 0.01 * rng.standard_normal((n, 3))
        cases.append((m, pts, factor * m.scale))
    return cases


def run(cases):
    return [curvature.discrete_mean_curvature_measure(m, p, rad) for m, p, rad in cases]


def normalize(out):
    return [np.asarray(x, dtype=float).tolist() for x in out]
