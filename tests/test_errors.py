"""Mistakes that used to give cryptic errors, NaN or silently wrong results."""
import warnings

import numpy as np
import pytest

import flowfields as ff


def p(x, y):
    return np.array([x, y], dtype=float)


ROT, EXP = ff.RotationField(p(0, 0)), ff.ExpansionField(p(1, 0))
GAUSS = ff.GaussianField(p(0, 0))
COMBINERS = [ff.FieldSum, ff.FieldMax, ff.FieldSelect]
IMAGE = np.random.default_rng(0).uniform(size=(6, 8, 3))


@pytest.mark.parametrize("cls", COMBINERS)
@pytest.mark.parametrize("weights", [[], [1.0], [1.0, 2.0, 3.0], [GAUSS]])
def test_one_weight_per_field(cls, weights):
    with pytest.raises(ValueError, match=f"{cls.__name__} needs one weight per field.* 2 fields"):
        cls([ROT, EXP], weights)


@pytest.mark.parametrize("cls", COMBINERS)
@pytest.mark.parametrize("bad", [lambda x: 1.0, "1", None, ROT, [1.0], np.ones(2)])
def test_weight_types(cls, bad):
    with pytest.raises(TypeError, match="weight 1 is a"):
        cls([ROT, EXP], [1.0, bad])


@pytest.mark.parametrize("cls", COMBINERS)
@pytest.mark.parametrize("weights", [
    None, [1, 2.0], (GAUSS, 0.5), np.array([1.0, 2.0]), [np.float32(1), np.int64(2)],
    [True, False], [np.array(0.5), GAUSS],
])
def test_valid_weights(cls, weights):
    assert np.linalg.norm(cls([ROT, EXP], weights)(p(0.3, 0.4))) == pytest.approx(1.0)


@pytest.mark.parametrize("cls", [ff.FieldMax, ff.FieldSelect])
def test_nothing_to_choose_from(cls):
    with pytest.raises(ValueError, match="at least one field"):
        cls([])


def test_an_empty_sum_is_still_zero():
    assert np.all(ff.FieldSum([])(p(1, 2)) == 0)


@pytest.mark.parametrize("bad", [-1.0, np.nan, np.inf])
def test_select_weights_that_are_not_probabilities(bad):
    with pytest.raises(ValueError, match="weight 1 is"):
        ff.FieldSelect([ROT, EXP], [1.0, bad])
    f = ff.FieldSelect([ROT, EXP], [1.0, ff.ConstantField(bad)], rng=0)
    with pytest.raises(ValueError, match="weight 1 is"):
        f(p(0.3, 0.4))


def test_sum_and_max_keep_negative_weights():
    assert ff.FieldSum([ROT], [-1.0])(p(1, 0)) == pytest.approx([0, -1])
    assert ff.FieldMax([ROT, EXP], [-2.0, -1.0])(p(3, 0)) == pytest.approx([1, 0])


@pytest.mark.parametrize("corner", [p(1, 0), p(0, 1), p(0, 0), p(np.nan, 1)])
def test_flat_boxes(corner):
    gray, color = IMAGE[:, :, 0], IMAGE
    for make in (lambda: ff.MatrixField(p(0, 0), corner, gray),
                 lambda: ff.KernelProbabilisticMatrixField(p(0, 0), corner, gray),
                 lambda: ff.MatrixColorField(p(0, 0), corner, color, n_colors=2)):
        with pytest.raises(ValueError, match="width and a height"):
            make()


@pytest.mark.parametrize("data", [IMAGE, IMAGE[:, 0, 0], np.zeros((0, 3)), 1.0])
@pytest.mark.parametrize("cls", [ff.MatrixField, ff.KernelProbabilisticMatrixField])
def test_matrix_field_shape(cls, data):
    with pytest.raises(ValueError, match="2D array"):
        cls(p(0, 0), p(1, 1), data)


@pytest.mark.parametrize("data", [IMAGE[:, :, 0], np.ones((6, 8, 4)), np.zeros((0, 8, 3))])
def test_color_field_shape(data):
    with pytest.raises(ValueError, match="H, W, 3"):
        ff.MatrixColorField(p(0, 0), p(1, 1), data, n_colors=2)


def test_sigma_zero():
    with pytest.raises(ValueError, match="sigma"):
        ff.GaussianField(p(0, 0), sigma=0)
    with pytest.raises(ValueError, match="sigma"):
        ff.KernelProbabilisticMatrixField(p(0, 0), p(1, 1), np.eye(2), sigma=0.0)


@pytest.mark.parametrize("temperature", [-0.1, np.nan])
def test_bad_temperature(temperature):
    with pytest.raises(ValueError, match="temperature"):
        ff.MatrixColorField(p(0, 0), p(1, 1), IMAGE, n_colors=2, temperature=temperature)


def test_temperature_zero_draws_the_most_common_color():
    image = np.zeros((10, 10, 3))
    image[:, 6:] = 1.0
    f = ff.MatrixColorField(p(0, 0), p(1, 1), image, n_colors=2, kernel_size=4.0, temperature=0, rng=0)
    assert all(np.all(f(p(0.9, 0.5)) == 0) for _ in range(30))
    image[:, 5:] = 1.0  # a tie
    f = ff.MatrixColorField(p(0, 0), p(1, 1), image, n_colors=2, kernel_size=4.0, temperature=0, rng=0)
    assert f.get_probs(p(0.5, 0.5)) == pytest.approx([0.5, 0.5])


def test_tiny_temperatures_tend_to_zero_without_warnings():
    cold = ff.MatrixColorField(p(0, 0), p(1, 1), IMAGE, n_colors=3, kernel_size=0.6, temperature=0)
    tiny = ff.MatrixColorField(p(0, 0), p(1, 1), IMAGE, n_colors=3, kernel_size=0.6, temperature=1e-320)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert tiny.get_probs(p(0.4, 0.6)) == pytest.approx(cold.get_probs(p(0.4, 0.6)))


def test_lists_work_as_arrays():
    x, listed = p(0.3, 0.4), [0.3, 0.4]
    gray = IMAGE[:, :, 0]
    pairs = [
        (ff.RotationField([0, 0]), ff.RotationField(p(0, 0))),
        (ff.ExpansionField([1, 0]), ff.ExpansionField(p(1, 0))),
        (ff.GaussianField([0, 0]), ff.GaussianField(p(0, 0))),
        (ff.BoxField([0, 0], [1, 1]), ff.BoxField(p(0, 0), p(1, 1))),
        (ff.MatrixField([0, 0], [1, 1], gray.tolist()), ff.MatrixField(p(0, 0), p(1, 1), gray)),
        (ff.MatrixField([0, 0], [1, 1], gray.tolist(), normalize=True),
         ff.MatrixField(p(0, 0), p(1, 1), gray, normalize=True)),
        (ff.KernelProbabilisticMatrixField([0, 0], [1, 1], gray.tolist()),
         ff.KernelProbabilisticMatrixField(p(0, 0), p(1, 1), gray)),
        (ff.MatrixColorField([0, 0], [1, 1], IMAGE.tolist(), n_colors=3, rng=1),
         ff.MatrixColorField(p(0, 0), p(1, 1), IMAGE, n_colors=3, rng=1)),
        (ff.NoiseField(rng=2), ff.NoiseField(rng=2)),
        (ff.NoiseField(rng=2, distribution="uniform"), ff.NoiseField(rng=2, distribution="uniform")),
        (ff.FieldSum([ff.RotationField([0, 0])], [0.5]), ff.FieldSum([ROT], [0.5])),
    ]
    for with_lists, with_arrays in pairs:
        assert with_lists(listed) == pytest.approx(with_arrays(x))


def test_a_center_array_is_not_copied():
    # Sketches can move a field by changing its center in place
    center = p(0, 0)
    f = ff.ExpansionField(center)
    center[0] = 2.0
    assert f(p(1, 0)) == pytest.approx([-1, 0])
