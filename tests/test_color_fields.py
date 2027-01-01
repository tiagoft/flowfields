import colorsys

import numpy as np
import pytest

import flowfields as ff
from flowfields.color_fields.matrixcolorfield import _hsv_cylinder_to_rgb, _rgb_to_hsv_cylinder
from flowfields.utils import kmeans


def p(x, y):
    return np.array([x, y], dtype=float)


class TestKmeans:
    def test_one_cluster_is_the_mean(self):
        data = np.random.default_rng(0).uniform(size=(30, 3))
        centers, labels = kmeans(data, 1, rng=0)
        assert centers[0] == pytest.approx(data.mean(axis=0))
        assert np.all(labels == 0)

    def test_finds_repeated_points(self):
        points = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0.5], [0.2, 0.2, 0.9]], dtype=float)
        data = np.random.default_rng(1).permutation(np.repeat(points, [5, 7, 4, 6], axis=0))
        centers, labels = kmeans(data, 4, rng=2)
        assert np.allclose(sorted(centers.tolist()), sorted(points.tolist()))
        assert np.allclose(centers[labels], data)

    def test_separated_blobs(self):
        rng = np.random.default_rng(3)
        means = np.array([[0, 0], [10, 0], [0, 10], [10, 10]], dtype=float)
        data = np.concatenate([m + 0.1 * rng.normal(size=(20, 2)) for m in means])
        centers, labels = kmeans(data, 4, rng=0)
        for m in means:
            assert np.min(np.linalg.norm(centers - m, axis=1)) < 0.1
        # each blob of 20 points ends up in a single cluster
        for b in range(4):
            assert len(set(labels[20 * b:20 * (b + 1)])) == 1

    def test_labels_are_the_nearest_centers(self):
        data = np.random.default_rng(4).uniform(size=(200, 3))
        centers, labels = kmeans(data, 5, rng=0)
        distances = np.linalg.norm(data[:, None, :] - centers[None, :, :], axis=2)
        assert np.array_equal(labels, np.argmin(distances, axis=1))

    def test_same_seed_same_result(self):
        data = np.random.default_rng(5).uniform(size=(300, 3))
        a, b = kmeans(data, 6, rng=9), kmeans(data, 6, rng=9)
        assert np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])

    def test_fewer_distinct_points_than_clusters(self):
        data = np.array([[0, 0, 0]] * 10 + [[1, 1, 1]] * 10, dtype=float)
        centers, labels = kmeans(data, 4, rng=0)
        assert np.all(np.isfinite(centers))
        assert {tuple(np.round(c, 9)) for c in centers} == {(0, 0, 0), (1, 1, 1)}

    @pytest.mark.parametrize("k", [0, 21])
    def test_invalid_number_of_clusters(self, k):
        with pytest.raises(ValueError):
            kmeans(np.zeros((20, 3)), k)


RED, BLUE = [0.9, 0.1, 0.1], [0.1, 0.2, 0.9]
# 20 rows x 40 columns: red on the left half, blue on the right
IMAGE = np.zeros((20, 40, 3))
IMAGE[:, :20] = RED
IMAGE[:, 20:] = BLUE


def two_colors(**kwargs):
    return ff.MatrixColorField(p(0, 0), p(2, 1), IMAGE, n_colors=2, kernel_size=0.2, **kwargs)


class TestMatrixColorField:
    def test_palette_is_the_image_colors(self):
        assert np.allclose(sorted(two_colors().palette.tolist()), sorted([RED, BLUE]))

    def test_cold_draws_the_local_color(self):
        f = two_colors(temperature=0.01, rng=0)
        for _ in range(20):
            assert f(p(0.2, 0.5)) == pytest.approx(RED)
            assert f(p(1.8, 0.5)) == pytest.approx(BLUE)

    def test_probabilities(self):
        f = two_colors(temperature=0.5)
        red = int(np.argmin(np.linalg.norm(f.palette - RED, axis=1)))
        probs = f.get_probs(p(0.2, 0.5))
        assert probs.sum() == pytest.approx(1.0)
        assert probs[red] > 0.8
        # On the border the 9 x 9 window has 5 red columns and 4 blue ones,
        # so z = [5/9, 4/9] and p_red = 1 / (1 + exp(-(1/9) / temperature))
        border = f.get_probs(p(1.0, 0.5))
        assert border[red] == pytest.approx(1 / (1 + np.exp(-(1 / 9) / 0.5)))

    @pytest.mark.parametrize("corners", [(p(0, 0), p(2, 1)), (p(2, 1), p(0, 0)),
                                         (p(0, 1), p(2, 0)), (p(2, 0), p(0, 1))])
    def test_first_row_is_at_the_highest_y_as_in_matrix_field(self, corners):
        # Red on the top half, blue on the bottom half
        image = np.zeros((20, 40, 3))
        image[:10] = RED
        image[10:] = BLUE
        color = ff.MatrixColorField(*corners, image, n_colors=2, kernel_size=0.2,
                                    temperature=0.01, rng=0)
        red_channel = ff.MatrixField(*corners, image[:, :, 0])
        for x, expected in [(p(1, 0.95), RED), (p(1, 0.05), BLUE)]:
            assert color(x) == pytest.approx(expected)
            assert red_channel(x) == pytest.approx(expected[0])

    def test_colors_absent_from_the_window_count_as_zero(self):
        # Every pixel of a one-pixel window is red: z = [1, 0]
        f = ff.MatrixColorField(p(0, 0), p(2, 1), IMAGE, n_colors=2, kernel_size=0.01, temperature=0.5)
        red = int(np.argmin(np.linalg.norm(f.palette - RED, axis=1)))
        for x in [p(0.2, 0.5), p(0, 0), p(0, 1)]:
            assert f.get_probs(x)[red] == pytest.approx(1 / (1 + np.exp(-1 / 0.5)))

    def test_very_low_temperature_gives_no_nan(self):
        f = two_colors(temperature=1e-9)
        assert np.all(np.isfinite(f.get_probs(p(0.5, 0.5))))

    def test_outside_uses_the_nearest_point(self):
        f = two_colors()
        assert f.get_probs(p(-5, 0.5)) == pytest.approx(f.get_probs(p(0, 0.5)))

    def test_same_seed_same_draws(self):
        a, b = two_colors(rng=4), two_colors(rng=4)
        for x in [p(0.9, 0.5), p(1.1, 0.2)] * 10:
            assert np.array_equal(a(x), b(x))


class TestKmeansSample:
    DATA = np.random.default_rng(6).uniform(size=(500, 3))

    def test_labels_cover_all_points_and_are_nearest(self):
        centers, labels = kmeans(self.DATA, 5, rng=0, sample_size=50)
        assert labels.shape == (500,)
        distances = np.linalg.norm(self.DATA[:, None, :] - centers[None, :, :], axis=2)
        assert np.array_equal(labels, np.argmin(distances, axis=1))

    def test_fraction_and_count_agree(self):
        a = kmeans(self.DATA, 4, rng=1, sample_size=0.1)
        b = kmeans(self.DATA, 4, rng=1, sample_size=50)
        assert np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])

    def test_whole_sample_is_the_same_as_none(self):
        a = kmeans(self.DATA, 4, rng=2)
        for size in (500, 1.0):
            b = kmeans(self.DATA, 4, rng=2, sample_size=size)
            assert np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])

    def test_sample_finds_separated_blobs(self):
        rng = np.random.default_rng(3)
        means = np.array([[0, 0], [10, 0], [0, 10], [10, 10]], dtype=float)
        data = np.concatenate([m + 0.1 * rng.normal(size=(500, 2)) for m in means])
        centers, _ = kmeans(data, 4, rng=0, sample_size=200)
        for m in means:
            assert np.min(np.linalg.norm(centers - m, axis=1)) < 0.1

    def test_too_large_warns_and_uses_all_points(self):
        a = kmeans(self.DATA, 4, rng=2)
        with pytest.warns(UserWarning, match="larger than the 500 points") as record:
            b = kmeans(self.DATA, 4, rng=2, sample_size=501)
        assert record[0].filename == __file__
        assert np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])

    @pytest.mark.parametrize("size", [0, -3, 0.0, 1.5, -0.2])
    def test_invalid_sample_size(self, size):
        with pytest.raises(ValueError):
            kmeans(self.DATA, 2, sample_size=size)

    def test_sample_smaller_than_clusters(self):
        with pytest.raises(ValueError, match="between 1 and 3"):
            kmeans(self.DATA, 4, sample_size=3)


class TestMatrixColorFieldSample:
    BIG = np.random.default_rng(8).uniform(size=(120, 100, 3))

    def test_small_image_with_the_default_gives_no_warning(self):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            two_colors()

    def test_too_large_sample_warns(self):
        with pytest.warns(UserWarning, match="larger than the 800 points"):
            two_colors(sample_size=801)

    def test_sample_size_reaches_kmeans(self):
        f = ff.MatrixColorField(p(0, 0), p(1, 1), self.BIG, n_colors=3, sample_size=500)
        centers, _ = kmeans(self.BIG.reshape(-1, 3), 3, rng=0, sample_size=500)
        assert np.array_equal(f.palette, centers)
        assert f.sample_size == 500

    def test_sampled_palette_still_finds_the_colors(self):
        assert np.allclose(sorted(two_colors(sample_size=0.2).palette.tolist()), sorted([RED, BLUE]))


class TestColorSpace:
    COLORS = np.concatenate([
        np.random.default_rng(9).uniform(size=(200, 3)),
        # black, white, gray, and every corner and tie of the RGB cube
        [[r, g, b] for r in (0, 0.5, 1) for g in (0, 0.5, 1) for b in (0, 0.5, 1)],
    ])

    def test_matches_colorsys(self):
        for rgb, point in zip(self.COLORS, _rgb_to_hsv_cylinder(self.COLORS)):
            h, s, v = colorsys.rgb_to_hsv(*rgb)
            angle = 2 * np.pi * h
            assert point == pytest.approx([s * np.cos(angle), s * np.sin(angle), v])

    def test_round_trip(self):
        assert np.allclose(_hsv_cylinder_to_rgb(_rgb_to_hsv_cylinder(self.COLORS)), self.COLORS)

    def test_rgb_is_the_default(self):
        image = TestMatrixColorFieldSample.BIG
        args = dict(n_colors=4, rng=0)
        a = ff.MatrixColorField(p(0, 0), p(1, 1), image, **args)
        b = ff.MatrixColorField(p(0, 0), p(1, 1), image, color_space="rgb", **args)
        centers, _ = kmeans(image.reshape(-1, 3), 4, rng=0, sample_size=10_000)
        assert a.color_space == "rgb"
        assert np.array_equal(a.palette, b.palette) and np.array_equal(a.palette, centers)

    def test_hsv_returns_rgb_colors(self):
        f = two_colors(color_space="hsv", temperature=0.01, rng=0)
        assert np.allclose(sorted(f.palette.tolist()), sorted([RED, BLUE]))
        assert f(p(0.2, 0.5)) == pytest.approx(RED)
        assert f(p(1.8, 0.5)) == pytest.approx(BLUE)

    def test_reds_on_both_sides_of_hue_zero_average_to_red(self):
        image = np.array([[[1.0, 0.0, 0.1], [1.0, 0.1, 0.0]]])
        f = ff.MatrixColorField(p(0, 0), p(1, 1), image, n_colors=1, color_space="hsv")
        r, g, b = f.palette[0]
        assert r == pytest.approx(1.0)
        assert g == pytest.approx(b) and g < 0.1

    def test_groups_by_hue_where_rgb_groups_by_brightness(self):
        reds = [[0.9, 0, 0], [0.45, 0, 0]]
        greens = [[0, 0.9, 0], [0, 0.45, 0]]
        image = np.array([reds + greens])
        f = ff.MatrixColorField(p(0, 0), p(1, 1), image, n_colors=2, color_space="hsv")
        assert np.allclose(sorted(f.palette.tolist()), [[0, 0.675, 0], [0.675, 0, 0]])

    @pytest.mark.parametrize("dtype", [np.uint8, float])
    def test_0_to_255_gives_the_same_palette_in_that_range(self, dtype):
        image = np.random.default_rng(2).integers(0, 256, size=(20, 20, 3)).astype(dtype)
        args = dict(n_colors=4, color_space="hsv")
        a = ff.MatrixColorField(p(0, 0), p(1, 1), image, **args)
        b = ff.MatrixColorField(p(0, 0), p(1, 1), image / 255.0, **args)
        assert np.allclose(a.palette, b.palette * 255)

    def test_the_image_is_not_changed(self):
        image = IMAGE.copy()
        f = ff.MatrixColorField(p(0, 0), p(2, 1), image, n_colors=2, color_space="hsv")
        assert np.array_equal(image, IMAGE) and np.array_equal(f.data, IMAGE)

    def test_unknown_space(self):
        with pytest.raises(ValueError, match="Unknown color_space: lab"):
            two_colors(color_space="lab")

    @pytest.mark.parametrize("bad", [-0.1, 256.0, float("nan")])
    def test_hsv_needs_a_known_range(self, bad):
        image = IMAGE.copy()
        image[0, 0, 0] = bad
        with pytest.raises(ValueError, match="from 0 to 1 or from 0 to 255"):
            ff.MatrixColorField(p(0, 0), p(2, 1), image, n_colors=2, color_space="hsv")


def test_call_takes_only_the_point():
    with pytest.raises(TypeError):
        two_colors(rng=0)(p(0.2, 0.5), random_state=0)
