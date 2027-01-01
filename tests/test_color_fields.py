import colorsys

import numpy as np
import pytest

import flowfields as ff
from flowfields.color_fields.matrixcolorfield import _hsv_cylinder_to_rgb, _rgb_to_hsv_cylinder
from flowfields.utils import gaussian_log_densities, gmm, kmeans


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


class TestGmm:
    MEANS = np.array([[0.2, 0.2, 0.2], [0.8, 0.5, 0.3]])
    COVARIANCES = np.array([
        [[4e-3, 2e-3, 0], [2e-3, 3e-3, 0], [0, 0, 1e-3]],
        [[1e-3, 0, -5e-4], [0, 2e-3, 0], [-5e-4, 0, 1e-3]],
    ])

    def test_log_density(self):
        x = np.array([[0.3, 0.1, 0.2]])
        for mean, cov in zip(self.MEANS, self.COVARIANCES):
            d = x[0] - mean
            density = np.exp(-d @ np.linalg.inv(cov) @ d / 2) / np.sqrt((2 * np.pi)**3 * np.linalg.det(cov))
            assert np.exp(gaussian_log_densities(x, mean[None], cov[None]))[0, 0] == pytest.approx(density)

    def test_one_component_has_the_mean_and_covariance(self):
        data = np.random.default_rng(0).uniform(size=(50, 3))
        weights, means, covariances = gmm(data, 1, rng=0, min_variance=0.0)
        assert weights == pytest.approx([1.0])
        assert means[0] == pytest.approx(data.mean(axis=0))
        assert np.allclose(covariances[0], np.cov(data.T, bias=True))

    def test_recovers_a_mixture(self):
        rng = np.random.default_rng(1)
        data = np.concatenate([rng.multivariate_normal(m, c, size=n)
                               for m, c, n in zip(self.MEANS, self.COVARIANCES, (6000, 2000))])
        weights, means, covariances = gmm(data, 2, rng=0)
        order = np.argsort(means[:, 0])
        assert weights[order] == pytest.approx([0.75, 0.25], abs=0.01)
        assert np.allclose(means[order], self.MEANS, atol=0.01)
        assert np.allclose(covariances[order], self.COVARIANCES, atol=4e-4)

    def test_repeated_points_stay_finite(self):
        data = np.array([[0, 0, 0]] * 10 + [[1, 1, 1]] * 10, dtype=float)
        for result in gmm(data, 4, rng=0):
            assert np.all(np.isfinite(result))

    def test_same_seed_same_result_with_a_sample(self):
        data = np.random.default_rng(5).uniform(size=(300, 3))
        for a, b in zip(gmm(data, 3, rng=9, sample_size=100), gmm(data, 3, rng=9, sample_size=100)):
            assert np.array_equal(a, b)


@pytest.mark.parametrize("space", ["rgb", "hsv"])
class TestGmmBackend:
    # IMAGE with some noise, so that the Gaussians have a width
    NOISY = np.clip(IMAGE + np.random.default_rng(7).normal(scale=0.03, size=IMAGE.shape), 0, 1)

    def field(self, space, image=NOISY, **kwargs):
        return ff.MatrixColorField(p(0, 0), p(2, 1), image, n_colors=2, backend="gmm",
                                   color_space=space, rng=0, **kwargs)

    def test_scale_zero_gives_the_mean_of_the_local_gaussian(self, space):
        f = self.field(space, std_scale=0)
        for x, color in [(p(0.2, 0.5), RED), (p(1.8, 0.5), BLUE)]:
            assert f(x) == pytest.approx(color, abs=0.03)
            assert np.array_equal(f(x), f.palette[np.argmax(f.get_probs(x))])

    def test_scale_changes_the_spread_at_runtime(self, space):
        f = self.field(space)
        spread = []
        for scale in (0.5, 1.0, 2.0):
            f.std_scale = scale
            spread.append(np.std([f(p(1.8, 0.5)) for _ in range(3000)], axis=0)[1])
        assert spread == pytest.approx([0.015, 0.03, 0.06], rel=0.15)

    def test_the_likeliest_gaussian_is_chosen(self, space):
        f = self.field(space)
        assert f.get_probs(p(0.2, 0.5)).sum() == 1
        assert len(set(f.labels[:, :20].ravel())) == len(set(f.labels[:, 20:].ravel())) == 1
        assert f.labels[0, 0] != f.labels[0, -1]

    def test_colors_stay_valid_at_a_high_scale(self, space):
        f = self.field(space, std_scale=50)
        colors = np.array([f(p(0.2, 0.5)) for _ in range(300)])
        assert colors.min() >= 0 and colors.max() <= 1

    def test_0_to_255(self, space):
        image = np.round(self.NOISY * 255).astype(np.uint8)
        a, b = self.field(space, image), self.field(space, image / 255.0)
        assert np.allclose(a.palette, b.palette * 255)
        assert np.allclose(a(p(0.2, 0.5)), b(p(0.2, 0.5)) * 255)

    def test_same_seed_same_draws(self, space):
        a, b = self.field(space), self.field(space)
        for _ in range(10):
            assert np.array_equal(a(p(0.2, 0.5)), b(p(0.2, 0.5)))

    def test_flat_image(self, space):
        f = self.field(space, np.full((5, 5, 3), 0.5))
        assert f(p(1, 0.5)) == pytest.approx([0.5] * 3, abs=0.02)

    @pytest.mark.parametrize("name, value", [("kernel_size", 0.1), ("temperature", 0.1)])
    def test_kmeans_arguments_warn(self, space, name, value):
        with pytest.warns(ff.UnusedArgumentWarning, match=f'ignores {name} with backend="gmm"'):
            self.field(space, **{name: value})


def test_std_scale_warns_with_kmeans():
    with pytest.warns(ff.UnusedArgumentWarning, match='ignores std_scale with backend="kmeans"') as record:
        ff.MatrixColorField(p(0, 0), p(2, 1), IMAGE, n_colors=2, std_scale=0.5)
    assert record[0].filename == __file__


def test_unknown_backend():
    with pytest.raises(ValueError, match="Unknown backend: foo"):
        two_colors(backend="foo")


@pytest.mark.parametrize("scale", [-1.0, float("nan")])
def test_invalid_std_scale(scale):
    with pytest.raises(ValueError, match="std_scale"):
        two_colors(std_scale=scale)


def test_call_takes_only_the_point():
    with pytest.raises(TypeError):
        two_colors(rng=0)(p(0.2, 0.5), random_state=0)
