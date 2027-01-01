import flowfields.vector_fields as vf
from _common import panels, save, strokes

# The same seed in all panels: only the arguments change.
fields = {
    "scale=0.25": vf.PerlinField(scale=0.25, rng=0),
    "scale=1": vf.PerlinField(scale=1.0, rng=0),
    "scale=0.25, normalize=False": vf.PerlinField(scale=0.25, normalize=False, rng=0),
}

fig, axes = panels(fields)
for ax, field in zip(axes, fields.values()):
    strokes(ax, field)
save(fig, __file__)
