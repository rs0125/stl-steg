"""Minimal binary STL reader/writer.

Preserves exact facet order, exact per-facet vertex order, the 80-byte header,
and the 2-byte per-facet attribute field verbatim.  This is the whole point:
libraries like trimesh may re-sort vertices or recompute normals, which would
destroy the rotation-based watermark channel.

An ASCII STL reader is included as a convenience for loading test data; writes
are always binary.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

import numpy as np

_FACET_STRUCT = struct.Struct("<12fH")  # normal(3) + 3 vertices(9) + attribute


@dataclass
class Facet:
    """One STL facet, exactly as stored in the file."""

    normal: np.ndarray  # (3,) float32
    vertices: np.ndarray  # (3, 3) float32, rows are V0, V1, V2 in file order
    attribute: int  # uint16 attribute byte count field, preserved verbatim


@dataclass
class Mesh:
    """A binary STL file held losslessly in memory.

    Array-of-structs is too slow for the experiments, so the canonical storage
    is three parallel numpy arrays; ``facet(i)`` gives the struct view.
    """

    header: bytes  # exactly 80 bytes
    normals: np.ndarray  # (F, 3) float32
    vertices: np.ndarray  # (F, 3, 3) float32
    attributes: np.ndarray  # (F,) uint16

    @property
    def facet_count(self) -> int:
        return len(self.vertices)

    def facet(self, i: int) -> Facet:
        return Facet(self.normals[i], self.vertices[i], int(self.attributes[i]))

    def copy(self) -> "Mesh":
        return Mesh(
            self.header,
            self.normals.copy(),
            self.vertices.copy(),
            self.attributes.copy(),
        )


def read_stl(path: str) -> Mesh:
    with open(path, "rb") as fh:
        data = fh.read()
    if _looks_ascii(data):
        return _read_ascii(data)
    return _read_binary(data)


def _looks_ascii(data: bytes) -> bool:
    if len(data) < 84:
        return True
    # A binary file of F facets is exactly 84 + 50*F bytes; if the size check
    # holds, trust binary even when the header starts with "solid".
    count = struct.unpack_from("<I", data, 80)[0]
    if len(data) == 84 + 50 * count:
        return False
    return data.lstrip()[:5].lower() == b"solid"


def _read_binary(data: bytes) -> Mesh:
    header = data[:80]
    count = struct.unpack_from("<I", data, 80)[0]
    expected = 84 + 50 * count
    if len(data) < expected:
        raise ValueError(f"truncated binary STL: {len(data)} < {expected} bytes")
    raw = np.frombuffer(data, dtype=np.uint8, count=50 * count, offset=84)
    raw = raw.reshape(count, 50)
    floats = raw[:, :48].copy().view("<f4").reshape(count, 12)
    attrs = raw[:, 48:50].copy().view("<u2").reshape(count)
    return Mesh(
        header=header,
        normals=floats[:, 0:3].copy(),
        vertices=floats[:, 3:12].reshape(count, 3, 3).copy(),
        attributes=attrs.copy(),
    )


def _read_ascii(data: bytes) -> Mesh:
    normals, vertices = [], []
    cur_normal, cur_verts = None, []
    for line in data.decode("ascii", errors="replace").splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "facet" and parts[1] == "normal":
            cur_normal = [float(x) for x in parts[2:5]]
            cur_verts = []
        elif parts[0] == "vertex":
            cur_verts.append([float(x) for x in parts[1:4]])
        elif parts[0] == "endfacet":
            normals.append(cur_normal)
            vertices.append(cur_verts)
    count = len(vertices)
    return Mesh(
        header=b"converted from ascii".ljust(80, b"\0"),
        normals=np.asarray(normals, dtype=np.float32),
        vertices=np.asarray(vertices, dtype=np.float32),
        attributes=np.zeros(count, dtype=np.uint16),
    )


def write_stl(mesh: Mesh, path: str) -> None:
    count = mesh.facet_count
    raw = np.empty((count, 50), dtype=np.uint8)
    floats = np.empty((count, 12), dtype="<f4")
    floats[:, 0:3] = mesh.normals
    floats[:, 3:12] = mesh.vertices.reshape(count, 9)
    raw[:, :48] = floats.view(np.uint8).reshape(count, 48)
    raw[:, 48:50] = (
        mesh.attributes.astype("<u2").view(np.uint8).reshape(count, 2)
    )
    header = mesh.header[:80].ljust(80, b"\0")
    with open(path, "wb") as fh:
        fh.write(header)
        fh.write(struct.pack("<I", count))
        fh.write(raw.tobytes())
