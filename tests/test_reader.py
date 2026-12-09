import numpy as np
from lasmap.core.reader import read_thinned
from tests.conftest import write_las


def test_thin_keeps_extent(synth_las, synth_xyz):
    out = read_thinned(str(synth_las), voxel=0.05, chunk=100_000)
    for a in range(3):
        assert abs(out[:, a].min() - synth_xyz[:, a].min()) < 0.06
        assert abs(out[:, a].max() - synth_xyz[:, a].max()) < 0.06


def test_thin_reduces_and_keeps_lowest(tmp_path):
    xyz = np.array([[1.01, 1.01, 4.5], [1.02, 1.02, 4.0], [3.0, 3.0, 1.0]])
    p = write_las(tmp_path / "t.las", xyz)
    out = read_thinned(str(p), voxel=1.0, chunk=1000)
    assert len(out) == 2
    assert np.isclose(out[np.argmin(out[:, 0]), 2], 4.0)


def test_chunking_equivalent(synth_las):
    a = read_thinned(str(synth_las), voxel=0.2, chunk=1000)
    b = read_thinned(str(synth_las), voxel=0.2, chunk=10**9)
    sa = a[np.lexsort(a.T)]
    sb = b[np.lexsort(b.T)]
    assert np.allclose(sa, sb)
