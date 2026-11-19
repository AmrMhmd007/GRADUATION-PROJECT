import pytest

pytest.importorskip("dlib")
import aiu_face_core as core  # noqa: E402


def test_model_constants_are_versioned_and_stable():
    assert core.MODEL_VERSION == "dlib-resnet-v1-128d" and core.EMBEDDING_DIM == 128


def test_embedding_is_unit_normalised_and_dimension_matches():
    import numpy as np
    from PIL import Image
    skdata = pytest.importorskip("skimage.data")
    im = np.asarray(Image.fromarray(skdata.astronaut()).crop((90, 20, 330, 260)).resize((480, 480)), dtype=np.uint8)
    a = core.analyze_single_face(im)
    assert len(a.embedding) == core.EMBEDDING_DIM and abs(sum(x * x for x in a.embedding) - 1) < 1e-9
