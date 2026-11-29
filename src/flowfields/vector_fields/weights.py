"""Checks on the weights of the fields that combine other fields."""

from collections.abc import Sequence
from numbers import Real

import numpy as np

from flowfields.scalar_fields import ScalarField
from flowfields.vector_fields.base import FlowField


def check_weights(
    owner: object,
    fields: Sequence[FlowField],
    weights: Sequence[float | ScalarField] | None,
) -> None:
    """
    Raises an error unless there is one weight for each field, and each weight
    is a number or a ``ScalarField``.  ``None`` is valid.
    """
    if weights is None:
        return
    name = type(owner).__name__
    if len(weights) != len(fields):
        raise ValueError(
            f"{name} needs one weight per field: got {len(weights)} weights "
            f"for {len(fields)} fields")
    for idx, weight in enumerate(weights):
        is_number = isinstance(weight, Real) or (
            isinstance(weight, np.ndarray) and weight.ndim == 0)
        if not is_number and not isinstance(weight, ScalarField):
            raise TypeError(
                f"{name} weights must be numbers or ScalarField instances: "
                f"weight {idx} is a {type(weight).__name__}")


def check_fields(owner: object, fields: Sequence[FlowField]) -> None:
    """
    Raises an error if there are no fields to choose from.
    """
    if len(fields) == 0:
        raise ValueError(f"{type(owner).__name__} needs at least one field")


def check_choice_weight(value: float, idx: int) -> None:
    """
    Raises an error unless a weight can be used as a selection probability.
    """
    if not 0 <= value < np.inf:
        raise ValueError(
            "FieldSelect weights must be finite and not negative: "
            f"weight {idx} is {value}")
