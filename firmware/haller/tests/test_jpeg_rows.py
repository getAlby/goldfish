"""The board's row source for Haller: rows of a JPEG picture decoded on demand (src/haller/jpeg_rows.c, TJpgDec).
Every band of rows equals the same rows of the whole picture decoded at once, with a restart marker per row of MCUs
(each band decoded from its own first MCU row) and without (decoded from the top); the pixels stay within one gray
level of Pillow's decoder. The lookup table of short Huffman codes (JD_FASTDECODE 2) gives the same pixels as the
decoder without it, in the same work pool."""
import ctypes
import io
import subprocess
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
Image = pytest.importorskip("PIL.Image")

SRC = Path(__file__).resolve().parent.parent.parent / "src" / "haller"
W, H = 480, 360


def build(tmp_path_factory, fast):
    out = tmp_path_factory.mktemp(f"jpeg_rows_{fast}")
    glue = out / "glue.c"
    glue.write_text(
        '#include "jpeg_rows.h"\n'
        "static jpeg_rows J;\n"
        "int jr_open(const uint8_t *p, size_t n) { return jpeg_rows_open(&J, p, n); }\n"
        "int jr_read(int y0, int y1, uint8_t *out) { return jpeg_rows_read(&J, y0, y1, out); }\n"
        "int jr_indexed(void) { return J.indexed; }\n"
        "long jr_cost(void) { return J.decoded_rows; }\n")
    so = out / "libjr.so"
    subprocess.run(["gcc", "-O2", "-shared", "-fPIC", f"-DJD_FASTDECODE={fast}", f"-I{SRC}", "-o", str(so), str(glue),
                    str(SRC / "jpeg_rows.c"), str(SRC / "tjpgd" / "tjpgd.c")], check=True)
    return ctypes.CDLL(str(so))


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    return build(tmp_path_factory, 2)   # as the firmware builds it


@pytest.fixture(scope="module")
def plain(tmp_path_factory):
    return build(tmp_path_factory, 1)   # no lookup table


def picture():
    rng = np.random.default_rng(7)
    a = (np.add.outer(np.arange(H), np.arange(W)) // 3 % 256).astype(np.uint8)
    a[100:220, 40:440] = rng.integers(0, 255, (120, 400))
    return a


def rows(lib, y0, y1):
    out = np.zeros((y1 - y0, W), np.uint8)
    assert lib.jr_read(y0, y1, out.ctypes.data_as(ctypes.c_void_p)) == 0
    return out


@pytest.mark.parametrize("markers", [True, False])
def test_bands_equal_whole(lib, markers):
    buf = io.BytesIO()
    Image.fromarray(picture()).save(buf, "JPEG", quality=90, **({"restart_marker_rows": 1} if markers else {}))
    data = buf.getvalue()
    assert lib.jr_open(data, len(data)) == 0
    assert lib.jr_indexed() == int(markers)
    whole = rows(lib, 0, H)
    pillow = np.asarray(Image.open(io.BytesIO(data)).convert("L"))
    assert np.abs(whole.astype(int) - pillow).max() <= 1
    rng = np.random.default_rng(1)
    for _ in range(100):
        y0 = int(rng.integers(0, H // 16)) * 16
        y1 = min(H, y0 + 16 * int(rng.integers(1, 5)))
        assert np.array_equal(rows(lib, y0, y1), whole[y0:y1])


@pytest.mark.parametrize("markers", [True, False])
@pytest.mark.parametrize("subsampling", [None, 0, 1, 2])
def test_lookup_table_changes_no_pixel(lib, plain, markers, subsampling):
    a = picture()
    if subsampling is not None:   # a color picture: its Y component
        a = np.stack((a, a[:, ::-1], a // 2), axis=-1)
    options = {"restart_marker_rows": 1} if markers else {}
    if subsampling is not None:
        options["subsampling"] = subsampling
    buf = io.BytesIO()
    Image.fromarray(a).save(buf, "JPEG", quality=95, **options)
    data = buf.getvalue()
    for decoder in (lib, plain):
        assert decoder.jr_open(data, len(data)) == 0
    reference = rows(plain, 0, H)
    assert np.array_equal(rows(lib, 0, H), reference)
    rng = np.random.default_rng(14)
    for _ in range(24):   # in any order, not on MCU rows
        y0 = int(rng.integers(0, H - 1))
        y1 = min(H, y0 + int(rng.integers(1, 97)))
        assert np.array_equal(rows(lib, y0, y1), reference[y0:y1])
