"""Vector field made of Perlin noise."""

import numpy as np

from flowfields.utils import lerp, normalize_vector, warn_unused_arguments
from flowfields.vector_fields.base import FlowField

TABLE_SIZE = 256


class PerlinField(FlowField):
    """
    Smooth random vector field: nearby points get similar vectors.

    Each coordinate of the vector is an independent 2D Perlin noise:

        v(x) = [noise_0(x / scale), noise_1(x / scale + 1/2)]

    A Perlin noise has a random unit vector (a gradient) at each corner of a
    grid of squares with side 1. Its value at a point is the interpolation, over
    the 4 corners of the square around the point, of the dot product between the
    corner's gradient and the offset from the corner to the point.  The
    interpolation weight is the fade curve 6t^5 - 15t^4 + 10t^3.

    Perlin noise is zero at every corner of its grid.  The shift of 1/2 keeps
    the two coordinates from being zero together at all corners, which would
    leave a regular grid of still points in the field.

    The randomness is drawn once, when the field is created: the same point
    always gives the same vector, unlike in ``NoiseField``.  The field repeats
    itself every ``256 * scale`` in x and in y.

    If ``normalize=True`` (default) the output is divided by its L2 norm, so
    only the direction changes across space.  Otherwise the length also varies
    smoothly, and each coordinate stays between -0.71 and 0.71.

    References:
        Ken Perlin. "An Image Synthesizer". Computer Graphics (SIGGRAPH '85
        Proceedings) 19(3), 1985. https://doi.org/10.1145/325165.325247
        (the noise)

        Ken Perlin. "Improving Noise". ACM Transactions on Graphics 21(3),
        2002. https://doi.org/10.1145/566654.566636, free copy at
        https://mrl.cs.nyu.edu/~perlin/paper445.pdf (the fade curve)

    Args:
        scale: Side of the squares of the grid, in the units of x.  A larger
            scale gives wider curves.
        normalize: Whether to L2-normalise the output vector.
        rng: Random generator, or a seed for one.  ``None`` takes a fresh
            seed from the operating system.
        **kwargs: Not used; each one gives an ``UnusedArgumentWarning``.
    """

    def __init__(
        self,
        scale: float = 1.0,
        normalize: bool = True,
        rng: np.random.Generator | int | None = None,
        **kwargs,
    ):
        warn_unused_arguments(self, kwargs)
        if not scale > 0:
            raise ValueError(f"PerlinField needs a scale above 0, got {scale}")
        self.scale = scale
        self.normalize = normalize
        self.rng = np.random.default_rng(rng)
        # One table of each kind for each coordinate of the output
        self.permutations = [self.rng.permutation(TABLE_SIZE) for _ in range(2)]
        self.angles = [self.rng.uniform(0.0, 2 * np.pi, size=TABLE_SIZE) for _ in range(2)]

    def __call__(self, x: np.ndarray) -> np.ndarray:
        """
        Returns the flowfield vector at point x.
        """
        px = x[0] / self.scale
        py = x[1] / self.scale
        v = np.array([self._noise(0, px, py), self._noise(1, px + 0.5, py + 0.5)])
        if self.normalize:
            v = normalize_vector(v)
        return v

    def _noise(self, k: int, px: float, py: float) -> float:
        """Perlin noise number k at the point (px, py) of the grid."""
        col = int(np.floor(px))
        row = int(np.floor(py))
        dx = px - col
        dy = py - row
        u = self._fade(dx)
        bottom = lerp(self._corner(k, col, row, dx, dy),
                      self._corner(k, col + 1, row, dx - 1, dy), u)
        top = lerp(self._corner(k, col, row + 1, dx, dy - 1),
                   self._corner(k, col + 1, row + 1, dx - 1, dy - 1), u)
        return lerp(bottom, top, self._fade(dy))

    def _corner(self, k: int, col: int, row: int, dx: float, dy: float) -> float:
        """Dot product of the gradient at a corner and the offset from it."""
        permutation = self.permutations[k]
        index = permutation[(permutation[col % TABLE_SIZE] + row) % TABLE_SIZE]
        angle = self.angles[k][index]
        return np.cos(angle) * dx + np.sin(angle) * dy

    @staticmethod
    def _fade(t: float) -> float:
        """Goes from 0 to 1 with zero first and second derivatives at both ends."""
        return t * t * t * (t * (6 * t - 15) + 10)
