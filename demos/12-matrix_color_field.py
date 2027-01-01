import numpy as np
from flowfields.color_fields import MatrixColorField
from _common import EIFFEL_MAX, EIFFEL_MIN, EIFFEL_X, EIFFEL_Y, RNG, eiffel, panels, save

data = eiffel()
options = {
    "n_colors=4": dict(n_colors=4, temperature=0.1),
    "n_colors=16": dict(n_colors=16, temperature=0.1),
    "n_colors=16, temperature=1": dict(n_colors=16, temperature=1.0),
}

fig, axes = panels(list(options), EIFFEL_X, EIFFEL_Y)
for ax, kwargs in zip(axes, options.values()):
    color_field = MatrixColorField(EIFFEL_MIN, EIFFEL_MAX, data, kernel_size=0.05, rng=RNG, **kwargs)
    points = RNG.uniform(EIFFEL_MIN, EIFFEL_MAX, size=(30000, 2))
    colors = [color_field(point) for point in points]
    ax.scatter(points[:, 0], points[:, 1], color=colors, s=3)
save(fig, __file__)

# The same number of colors, found in each color space.
spaces = ["rgb", "hsv"]
fig, axes = panels([f'color_space="{s}"' for s in spaces], EIFFEL_X, EIFFEL_Y)
for ax, space in zip(axes, spaces):
    color_field = MatrixColorField(EIFFEL_MIN, EIFFEL_MAX, data, n_colors=6, temperature=0.1, color_space=space, rng=RNG)
    points = RNG.uniform(EIFFEL_MIN, EIFFEL_MAX, size=(30000, 2))
    ax.scatter(points[:, 0], points[:, 1], color=[color_field(point) for point in points], s=3)
    # The palette, from dark to light
    palette = sorted(color_field.palette.tolist(), key=sum)
    ax.inset_axes([0, -0.1, 1, 0.08], xticks=[], yticks=[]).imshow([palette], aspect="auto")
save(fig, __file__, "_color_space")

# One mixture of Gaussians, with its standard deviation scaled between draws.
color_field = MatrixColorField(EIFFEL_MIN, EIFFEL_MAX, data, n_colors=6, backend="gmm", rng=RNG)
scales = [0, 1, 3]
fig, axes = panels([f'backend="gmm", std_scale={s}' for s in scales], EIFFEL_X, EIFFEL_Y)
for ax, scale in zip(axes, scales):
    color_field.std_scale = scale
    points = RNG.uniform(EIFFEL_MIN, EIFFEL_MAX, size=(30000, 2))
    ax.scatter(points[:, 0], points[:, 1], color=[color_field(point) for point in points], s=3)
save(fig, __file__, "_gmm")
