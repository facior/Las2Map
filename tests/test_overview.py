import numpy as np
from conftest import BLD, terrain_z
from lasmap.core.overview import sample_points, build_overview


def test_small_file_read_whole(synth_las, synth_xyz):
    xyz = sample_points(str(synth_las))
    assert len(xyz) == len(synth_xyz)


def test_large_file_sampled_everywhere(synth_las, synth_xyz):
    # mniej docelowych punktów niż w pliku -> próbkowanie przez mapowanie pamięci
    xyz = sample_points(str(synth_las), target=20_000, run=16)
    assert 15_000 <= len(xyz) <= 20_000
    # wartości to prawdziwe punkty z pliku (dokładność zapisu 1 mm)
    assert xyz[:, 0].min() >= -0.01 and xyz[:, 0].max() <= 60.01
    # próbka pokrywa cały teren, nie jeden fragment
    h, _, _ = np.histogram2d(xyz[:, 0], xyz[:, 1], bins=4, range=[[0, 60], [0, 60]])
    assert (h > 0).all()


def test_overview_image_and_pick(synth_xyz):
    ov = build_overview(synth_xyz)
    assert ov.image.ndim == 3 and ov.image.dtype == np.uint8
    # narożnik budynku: wysokość gruntu przy ścianie, nie dachu
    x0, y0 = BLD[0], BLD[1]
    z = ov.pick(x0 - 0.05, y0 - 0.05)
    assert abs(z - terrain_z(x0)) < 0.1
    assert ov.pick(500, 500) is None
