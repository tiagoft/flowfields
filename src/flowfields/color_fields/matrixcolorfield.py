"""Color field that draws colors from the local palette of an image."""

import warnings

import numpy as np

from flowfields.color_fields.base import ColorField
from flowfields.utils import (
    UnusedArgumentWarning,
    check_box,
    gaussian_log_densities,
    gmm,
    kmeans,
    warn_unused_arguments,
)


class MatrixColorField(ColorField):
    """
    A color field that is defined by a matrix of colors.

    The colors of the matrix are reduced to ``n_colors`` groups, and
    ``backend`` chooses how.

    With ``backend="kmeans"`` (default), the groups are a palette found with
    k-means.  At each point x, a palette color is drawn according to how many
    pixels of that color there are in a square window around x:

        p_k(x) ∝ exp( z_k(x) / temperature )

    where z_k(x) is the fraction of the window's pixels in color k.

    With ``backend="gmm"``, the groups are the Gaussians of a mixture fitted
    to the colors.  At each point x, the Gaussian k with the highest
    likelihood for the color c(x) of the pixel at x is chosen, and a new color
    is drawn from it:

        k = argmax_k Normal(c(x); mean_k, cov_k)
        color ~ Normal(mean_k, std_scale^2 * cov_k)

    ``std_scale`` can be changed at any time (``field.std_scale = 0.5``).
    Draws outside the range of valid colors are clipped to it.  ``palette``
    has the means of the Gaussians.  ``kernel_size`` and ``temperature`` are
    only for ``"kmeans"``, and ``std_scale`` is only for ``"gmm"``.

    As in ``MatrixField``, the first row of the matrix is at the top of the
    box (the highest y), and swapping the corners changes nothing.

    With ``color_space="hsv"``, the colors are grouped (and, with ``"gmm"``,
    drawn) by hue, saturation and value.  The hue is an angle, so 359° and 1°
    must be neighbours: each color becomes the point

        (s * cos(h), s * sin(h), v)

    of the HSV cylinder, where grays (s = 0) are together on the axis whatever
    their hue.  The image and the colors that the field returns are in RGB in
    both cases.

    Args:
        min_corner: One corner of the bounding box.
        max_corner: The opposite corner of the bounding box.
        data: Array of RGB colors with shape (H, W, 3).
        n_colors: Size of the palette, or number of Gaussians.
        random_state: Seed for the grouping (``flowfields.utils.kmeans`` or
            ``flowfields.utils.gmm``).  It does not affect the color draws,
            which use ``rng``.
        kernel_size: Side of the window, as a fraction of the largest side of
            the matrix.
        temperature: Lower values favour the most common color in the window,
            and higher values approach a uniform draw from the whole palette,
            including colors that are absent from the window.  0 always draws
            the most common color, or one of them if they tie.
        rng: Random generator for the color draws, or a seed for one.
            ``None`` takes a fresh seed from the operating system.
        sample_size: Number of pixels used to find the palette or the mixture:
            an int is a number of pixels, a float in (0, 1] is a fraction of
            them, and ``None`` uses them all.  Every pixel then takes its
            nearest palette color or its likeliest Gaussian.  A number larger
            than the image warns and uses all the pixels, except for the
            default, which uses all the pixels of a small image without a
            warning.
        color_space: Space where the colors are grouped, either ``"rgb"`` or
            ``"hsv"``.  ``"hsv"`` and ``backend="gmm"`` need colors from 0 to
            1 or from 0 to 255: they are read as 0 to 255 if any value is
            above 1.
        backend: How the colors are grouped and drawn, either ``"kmeans"`` or
            ``"gmm"``.
        std_scale: Multiplies the standard deviation of the Gaussians when
            drawing.  Higher values give more distant colors, lower values
            stay closer to the mean, and 0 always gives the mean.
    """

    DEFAULT_SAMPLE_SIZE = 10_000

    def __init__(
        self,
        min_corner: np.ndarray,
        max_corner: np.ndarray,
        data: np.ndarray,
        n_colors: int,
        random_state: int = 0,
        kernel_size: float = 0.05,
        temperature: float = 1.0,
        rng: np.random.Generator | int | None = None,
        sample_size: int | float | None = DEFAULT_SAMPLE_SIZE,
        color_space: str = "rgb",
        backend: str = "kmeans",
        std_scale: float = 1.0,
        **kwargs,
    ):
        warn_unused_arguments(self, kwargs)
        self.min_corner = np.minimum(min_corner, max_corner)
        self.max_corner = np.maximum(min_corner, max_corner)
        check_box(self, self.min_corner, self.max_corner)
        self.data = np.asarray(data)
        if self.data.ndim != 3 or self.data.shape[2] != 3 or self.data.size == 0:
            raise ValueError(
                "MatrixColorField needs an array of RGB colors with shape "
                f"(H, W, 3): the shape of data is {self.data.shape}")
        if not temperature >= 0:
            raise ValueError(
                f"temperature must be 0 or more, got {temperature}")
        if color_space not in ("rgb", "hsv"):
            raise ValueError(f"Unknown color_space: {color_space}")
        if backend not in ("kmeans", "gmm"):
            raise ValueError(f"Unknown backend: {backend}")
        if not std_scale >= 0:
            raise ValueError(f"std_scale must be 0 or more, got {std_scale}")
        if backend == "gmm":
            unused = {"kernel_size": kernel_size != 0.05, "temperature": temperature != 1.0}
        else:
            unused = {"std_scale": std_scale != 1.0}
        for name, changed in unused.items():
            if changed:
                warnings.warn(
                    f'MatrixColorField ignores {name} with backend="{backend}"',
                    UnusedArgumentWarning,
                    stacklevel=2,
                )
        self.n_colors = n_colors
        self.random_state = random_state
        self.kernel_size = kernel_size
        self.temperature = temperature
        self.rng = np.random.default_rng(rng)
        self.sample_size = sample_size
        self.color_space = color_space
        self.backend = backend
        self.std_scale = std_scale

        h, w, _ = self.data.shape
        if sample_size == self.DEFAULT_SAMPLE_SIZE and h * w <= sample_size:
            sample_size = None
        pixels = self.data.reshape(-1, 3)
        self._white = 1.0  # the highest value of a channel, where it matters
        if color_space == "hsv" or backend == "gmm":
            if not (np.min(pixels) >= 0 and np.max(pixels) <= 255):
                raise ValueError(
                    'color_space="hsv" and backend="gmm" need colors from 0 to 1 or from 0 to 255')
            self._white = 255.0 if np.max(pixels) > 1 else 1.0
            pixels = pixels / self._white
        if color_space == "hsv":
            pixels = _rgb_to_hsv_cylinder(pixels)

        if backend == "gmm":
            _, self.means, covariances = gmm(
                pixels, self.n_colors, rng=self.random_state, sample_size=sample_size)
            self.palette = np.array([self._to_rgb(mean) for mean in self.means])
            # The Gaussian of every pixel, and the matrices that turn
            # independent normal draws into draws from each Gaussian
            densities = gaussian_log_densities(pixels, self.means, covariances)
            self.labels = np.argmax(densities, axis=1).reshape(h, w)
            self.factors = np.linalg.cholesky(covariances)
            return

        # The palette: the n_colors centers of the image's pixels, and the
        # palette color of every pixel
        centers, labels = kmeans(
            pixels,
            self.n_colors,
            rng=self.random_state,
            sample_size=sample_size,
        )
        if color_space == "hsv":
            centers = _hsv_cylinder_to_rgb(centers) * self._white
        self.palette = centers
        labels = labels.reshape(h, w)

        # One integral image (2D prefix sum) per palette color, so windowed
        # pixel counts can be looked up in O(1) on every get_probs call.
        self.integral_images = np.zeros((self.n_colors, h + 1, w + 1), dtype=np.int32)
        for k in range(self.n_colors):
            mask = labels == k
            self.integral_images[k, 1:, 1:] = mask.cumsum(axis=0).cumsum(axis=1)

    def get_probs(self, x: np.ndarray) -> np.ndarray:
        """
        Returns the probability of each palette color at point x.

        With ``backend="gmm"``, it is 1 for the Gaussian of the pixel at x and
        0 for the others.  Points outside the bounding box use the nearest
        point inside it.
        """
        center_y, center_x = self._pixel(x)
        if self.backend == "gmm":
            return (np.arange(self.n_colors) == self.labels[center_y, center_x]).astype(float)

        # Select a window from the data matrix based on the kernel size
        h, w, _ = self.data.shape
        half_k = int(self.kernel_size * max(w, h) / 2)
        x_min = max(center_x - half_k, 0)
        x_max = min(center_x + half_k + 1, w)
        y_min = max(center_y - half_k, 0)
        y_max = min(center_y + half_k + 1, h)

        # Count the number of pixels closest to each cluster center within the
        # window via an O(1) integral-image box-sum lookup.
        count = (
            self.integral_images[:, y_max, x_max]
            - self.integral_images[:, y_min, x_max]
            - self.integral_images[:, y_max, x_min]
            + self.integral_images[:, y_min, x_min]
        ).astype(float)

        z = count / count.sum()  # Fraction of the window in each color
        if self.temperature == 0:  # The limit: only the most common color
            probs = (z == z.max()).astype(float)
        else:
            # Subtracting first keeps np.exp and the division from overflowing
            # to NaN at low temperatures
            with np.errstate(over="ignore"):
                probs = np.exp((z - z.max()) / self.temperature)
        probs /= probs.sum()  # Normalize to get probabilities
        return probs

    def _pixel(self, x: np.ndarray) -> tuple[int, int]:
        """Row and column of the pixel at point x"""
        # Get the normalized coordinates of x in the range [0, 1]
        t = (x - self.min_corner) / (self.max_corner - self.min_corner)
        t = np.clip(t, 0.0, 1.0)
        h, w, _ = self.data.shape
        # Rows grow downward and y grows upward, as in MatrixField
        return int((1.0 - t[1]) * (h-1)), int(t[0] * (w-1))

    def _to_rgb(self, point: np.ndarray) -> np.ndarray:
        """RGB color, in the range of the image, of a point of the mixture's space"""
        if self.color_space == "hsv":
            # Only the value: the conversion limits the saturation
            point = np.array([point[0], point[1], np.clip(point[2], 0.0, 1.0)])
            point = _hsv_cylinder_to_rgb(point.reshape(1, 3))[0]
        return np.clip(point, 0.0, 1.0) * self._white

    def __call__(self, x: np.ndarray) -> np.ndarray:
        """
        Draws a color for point x and returns it as an RGB array.
        """
        if self.backend == "gmm":
            k = self.labels[self._pixel(x)]
            offset = self.factors[k] @ self.rng.normal(size=3)
            return self._to_rgb(self.means[k] + self.std_scale * offset)
        probs = self.get_probs(x)
        sample = self.rng.choice(self.n_colors, p=probs.flatten())
        return self.palette[sample]


def _rgb_to_hsv_cylinder(colors: np.ndarray) -> np.ndarray:
    """RGB colors in [0, 1], one per row, as points (s cos h, s sin h, v)"""
    r, g, b = colors.T
    value = np.max(colors, axis=1)
    chroma = value - np.min(colors, axis=1)
    # Grays have chroma 0 and black has value 0: dividing by 1 keeps their
    # hue and saturation at 0
    safe_chroma = np.where(chroma > 0, chroma, 1.0)
    saturation = chroma / np.where(value > 0, value, 1.0)
    sector = np.where(  # the hue, from 0 to 6 around the circle
        value == r, (g - b) / safe_chroma,
        np.where(value == g, (b - r) / safe_chroma + 2, (r - g) / safe_chroma + 4))
    hue = sector * np.pi / 3
    return np.stack([saturation * np.cos(hue), saturation * np.sin(hue), value], axis=1)


def _hsv_cylinder_to_rgb(points: np.ndarray) -> np.ndarray:
    """Inverse of _rgb_to_hsv_cylinder"""
    px, py, value = points.T
    saturation = np.minimum(np.hypot(px, py), 1.0)
    sector = np.arctan2(py, px) * 3 / np.pi
    channels = []
    for offset in (5, 3, 1):  # red, green, blue
        k = (offset + sector) % 6
        channels.append(value * (1 - saturation * np.clip(np.minimum(k, 4 - k), 0, 1)))
    return np.stack(channels, axis=1)
