"""Generate synthetic test meshes with trimesh and save as binary STL.

trimesh is used ONLY here (mesh synthesis / subdivision); all watermark work
uses stlmark.stl_io.
"""

import sys

import numpy as np
import trimesh

sys.path.insert(0, ".")
from stlmark import stl_io

OUT = "test_models"


def save(mesh: trimesh.Trimesh, name: str):
    path = f"{OUT}/{name}.stl"
    mesh.export(path, file_type="stl")  # binary
    check = stl_io.read_stl(path)
    print(f"{name:28s} facets={check.facet_count}")


def main():
    save(trimesh.creation.box(extents=[10, 10, 10]), "synth_cube")
    for s in (2, 3, 4, 5):
        save(trimesh.creation.icosphere(subdivisions=s, radius=10.0),
             f"synth_icosphere_s{s}")
    save(
        trimesh.creation.torus(
            major_radius=10.0, minor_radius=3.0,
            major_sections=48, minor_sections=24,
        ),
        "synth_torus",
    )
    # high-res: subdivided icosphere, tens of thousands of facets
    save(trimesh.creation.icosphere(subdivisions=6, radius=10.0),
         "synth_sphere_hires")
    # real mesh, subdivided once so the full scheme fits (4x facets)
    ft = trimesh.load("test_models/featuretype.stl")
    ft = trimesh.Trimesh(*trimesh.remesh.subdivide(ft.vertices, ft.faces))
    save(ft, "featuretype_subdiv")


if __name__ == "__main__":
    main()
