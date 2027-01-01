"""Helpers for opening images and for working with 2D vectors."""

import difflib
import inspect
import warnings

import numpy as np
from PIL import Image, ImageOps


class UnusedArgumentWarning(UserWarning):
    """A field was given keyword arguments that it does not use

    Fields accept and ignore unknown keyword arguments, so one field type can
    replace another with a slightly different API.  This warning catches
    typos such as ``normalise=False``.  To swap fields on purpose without it:

        warnings.simplefilter("ignore", flowfields.UnusedArgumentWarning)
    """


def warn_unused_arguments(field: object, kwargs: dict) -> None:
    """Warn that a field ignores the keyword arguments in kwargs

    Fields call it from ``__init__`` with their ``**kwargs``.  The warning
    names each argument and, when one is close to a parameter of the field,
    suggests it.  It points to the line that created the field.

    Args:
        field (object): The field being created
        kwargs (dict): The keyword arguments the field does not use
    """
    if not kwargs:
        return
    cls = type(field)
    parameters = [
        name for name in inspect.signature(cls.__init__).parameters
        if name not in ("self", "kwargs")
    ]
    names = []
    for name in kwargs:
        close = difflib.get_close_matches(name, parameters, n=1)
        hint = f" (did you mean '{close[0]}'?)" if close else ""
        names.append(f"'{name}'{hint}")
    plural = "s" if len(names) > 1 else ""
    # stacklevel 3: this function, the field's __init__, the caller
    warnings.warn(
        f"{cls.__name__} ignores the argument{plural} {', '.join(names)}",
        UnusedArgumentWarning,
        stacklevel=3,
    )


def check_box(field: object, min_corner: np.ndarray, max_corner: np.ndarray) -> None:
    """Raise an error if a box over which a field stretches a matrix is flat

    Args:
        field (object): The field being created
        min_corner (np.ndarray): Lowest x and y of the box
        max_corner (np.ndarray): Highest x and y of the box
    """
    if not np.all(max_corner > min_corner):
        raise ValueError(
            f"{type(field).__name__} needs a box with a width and a height: "
            f"its corners are {list(map(float, min_corner))} and "
            f"{list(map(float, max_corner))}")


def open_image(filename: str, mode: str = "RGB") -> np.ndarray:
    """Open an image file as an array of pixels

    Photos with an EXIF orientation are rotated or flipped to be upright, as
    image viewers show them.

    Args:
        filename (str): Path to the image file
        mode (str): Pillow color mode. Use "RGB" for color and "L" for
            grayscale.

    Returns:
        np.ndarray: Pixels as floats in [0, 1], with shape (H, W, 3) for "RGB"
            and (H, W) for "L"
    """
    with Image.open(filename) as img:
        upright = ImageOps.exif_transpose(img)
        return np.array(upright.convert(mode), dtype=float) / 255.0


def kmeans(
    data: np.ndarray,
    n_clusters: int,
    rng: np.random.Generator | int | None = None,
    max_iter: int = 100,
    tol: float = 1e-4,
    sample_size: int | float | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Group points into n_clusters clusters with k-means

    The first centers are chosen with k-means++: each new center is a data
    point drawn with probability proportional to its squared distance to the
    nearest center so far.  Then each point goes to its nearest center and
    each center moves to the mean of its points (Lloyd's algorithm).  It
    stops when no point changes cluster, when the centers move less than
    ``tol`` times the variance of the data (the sum of the squared moves,
    over the mean variance of the dimensions, as in scikit-learn), or after
    max_iter rounds.  A cluster that loses all its points keeps its previous
    center.

    With ``sample_size``, the centers are found from a random sample of the
    points, drawn without replacement, and then every point goes to its
    nearest center.  This is much faster on large images and gives nearly
    the same centers.

    Args:
        data (np.ndarray): Points with shape (n_points, n_dims), such as the
            pixels of an image reshaped to (H * W, 3)
        n_clusters (int): Number of clusters, from 1 to the number of points
            used to find the centers
        rng (np.random.Generator | int | None): Random generator for the
            sample and the first centers, or a seed for one.  None takes a
            fresh seed from the operating system.
        max_iter (int): Maximum number of rounds
        tol (float): Relative tolerance on the moves of the centers
        sample_size (int | float | None): Number of points that find the
            centers: an int is a number of points, and a float in (0, 1] is
            a fraction of them.  None uses all the points.  A number larger
            than n_points warns and uses all the points.

    Returns:
        tuple[np.ndarray, np.ndarray]: The centers, with shape
            (n_clusters, n_dims), and the cluster of each point, with shape
            (n_points,)
    """
    rng = np.random.default_rng(rng)
    data = np.asarray(data, dtype=float)
    n_points = data.shape[0]
    n_sample = _sample_count(sample_size, n_points)
    if n_sample < n_points:
        fit = data[rng.choice(n_points, size=n_sample, replace=False)]
    else:
        fit = data
    if not 1 <= n_clusters <= n_sample:
        raise ValueError(
            f"n_clusters must be between 1 and {n_sample}, got {n_clusters}")

    centers, labels = _lloyd(fit, n_clusters, rng, max_iter, tol)
    if fit is not data:
        labels = _nearest_center(data, centers)
    return centers, labels


def gmm(
    data: np.ndarray,
    n_components: int,
    rng: np.random.Generator | int | None = None,
    max_iter: int = 100,
    tol: float = 1e-3,
    sample_size: int | float | None = None,
    min_variance: float = 1e-6,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Fit a mixture of n_components Gaussians to points

    Starts from the clusters of ``kmeans`` and improves them with the EM
    algorithm: each point is shared among the Gaussians in proportion to
    weight * density, and then each Gaussian takes the weight, mean and full
    covariance of its share of the points.  It stops when the mean
    log-likelihood of the points changes by less than ``tol``, or after
    max_iter rounds.  A Gaussian that loses all its points keeps its previous
    mean and covariance.

    Args:
        data (np.ndarray): Points with shape (n_points, n_dims)
        n_components (int): Number of Gaussians, from 1 to the number of
            points used to fit them
        rng (np.random.Generator | int | None): Random generator for the
            sample and for kmeans, or a seed for one.  None takes a fresh
            seed from the operating system.
        max_iter (int): Maximum number of rounds
        tol (float): Smallest change of the mean log-likelihood to go on
        sample_size (int | float | None): Number of points that fit the
            mixture, as in kmeans
        min_variance (float): Added to the variance of each dimension, so
            that a Gaussian on repeated points is narrow but still valid.
            The default suits data with values around 1.

    Returns:
        tuple[np.ndarray, np.ndarray, np.ndarray]: The weights, with shape
            (n_components,), the means, with shape (n_components, n_dims),
            and the covariances, with shape (n_components, n_dims, n_dims)
    """
    rng = np.random.default_rng(rng)
    data = np.asarray(data, dtype=float)
    n_points, n_dims = data.shape
    n_sample = _sample_count(sample_size, n_points)
    if n_sample < n_points:
        data = data[rng.choice(n_points, size=n_sample, replace=False)]

    means, labels = kmeans(data, n_components, rng=rng)
    weights = np.zeros(n_components)
    covariances = np.zeros((n_components, n_dims, n_dims))
    covariances[:] = min_variance * np.eye(n_dims)
    shares = (labels[:, None] == np.arange(n_components)).astype(float)
    previous = -np.inf
    for _ in range(max_iter):
        # Each Gaussian takes the statistics of its share of the points
        for k in range(n_components):
            total = np.sum(shares[:, k])
            weights[k] = total / n_sample
            if total > 1e-10:
                means[k] = shares[:, k] @ data / total
                centered = data - means[k]
                covariances[k] = (shares[:, k] * centered.T) @ centered / total
                covariances[k] += min_variance * np.eye(n_dims)

        # Each point is shared among the Gaussians
        with np.errstate(divide="ignore"):  # log(0) = -inf: no share
            joint = np.log(weights) + gaussian_log_densities(data, means, covariances)
        highest = np.max(joint, axis=1, keepdims=True)
        shares = np.exp(joint - highest)
        totals = np.sum(shares, axis=1, keepdims=True)
        shares /= totals
        likelihood = np.mean(highest + np.log(totals))
        if abs(likelihood - previous) < tol:
            break
        previous = likelihood

    return weights, means, covariances


def gaussian_log_densities(
    data: np.ndarray, means: np.ndarray, covariances: np.ndarray
) -> np.ndarray:
    """Log of the density of each Gaussian at each point

    Args:
        data (np.ndarray): Points with shape (n_points, n_dims)
        means (np.ndarray): Means with shape (n_components, n_dims)
        covariances (np.ndarray): Covariances with shape
            (n_components, n_dims, n_dims)

    Returns:
        np.ndarray: Log-densities with shape (n_points, n_components)
    """
    n_points, n_dims = data.shape
    result = np.empty((n_points, len(means)))
    for k in range(len(means)):
        factor = np.linalg.cholesky(covariances[k])  # factor @ factor.T
        z = np.linalg.solve(factor, (data - means[k]).T)
        log_det = 2 * np.sum(np.log(np.diag(factor)))
        result[:, k] = -0.5 * (np.sum(z**2, axis=0) + log_det + n_dims * np.log(2 * np.pi))
    return result


def _sample_count(sample_size: int | float | None, n_points: int) -> int:
    """How many of n_points a kmeans or gmm sample_size stands for"""
    if sample_size is None:
        return n_points
    if isinstance(sample_size, (int, np.integer)) and not isinstance(sample_size, bool):
        if sample_size < 1:
            raise ValueError(f"sample_size must be at least 1, got {sample_size}")
        if sample_size > n_points:
            warnings.warn(
                f"sample_size {sample_size} is larger than the {n_points} "
                "points, so all of them are used",
                stacklevel=3,
            )
            return n_points
        return int(sample_size)
    if isinstance(sample_size, (float, np.floating)):
        if not 0 < sample_size <= 1:
            raise ValueError(
                f"a fractional sample_size must be in (0, 1], got {sample_size}")
        return max(1, round(sample_size * n_points))
    raise TypeError(
        f"sample_size must be an int, a float or None, got {type(sample_size).__name__}")


def _lloyd(
    data: np.ndarray,
    n_clusters: int,
    rng: np.random.Generator,
    max_iter: int,
    tol: float,
) -> tuple[np.ndarray, np.ndarray]:
    """k-means++ initialization, then Lloyd's algorithm, as in kmeans"""
    n_points = data.shape[0]

    # k-means++ initialization
    centers = np.empty((n_clusters, data.shape[1]))
    centers[0] = data[rng.integers(n_points)]
    distances = np.sum((data - centers[0])**2, axis=1)
    for k in range(1, n_clusters):
        total = np.sum(distances)
        if total > 0:
            idx = rng.choice(n_points, p=distances / total)
        else:  # every point is already on a center
            idx = rng.integers(n_points)
        centers[k] = data[idx]
        distances = np.minimum(distances, np.sum((data - centers[k])**2, axis=1))

    # Lloyd's algorithm
    threshold = tol * np.mean(np.var(data, axis=0))
    labels = _nearest_center(data, centers)
    for _ in range(max_iter):
        moved = 0.0
        for k in range(n_clusters):
            members = data[labels == k]
            if len(members) > 0:
                new_center = np.mean(members, axis=0)
                moved += np.sum((new_center - centers[k])**2)
                centers[k] = new_center
        new_labels = _nearest_center(data, centers)
        if np.array_equal(new_labels, labels):
            break
        labels = new_labels
        if moved <= threshold:
            break

    return centers, labels


def _nearest_center(data: np.ndarray, centers: np.ndarray) -> np.ndarray:
    """Index of the nearest center to each point; ties go to the first one"""
    best = np.full(data.shape[0], np.inf)
    labels = np.zeros(data.shape[0], dtype=int)
    for k in range(centers.shape[0]):
        distances = np.sum((data - centers[k])**2, axis=1)
        closer = distances < best
        best[closer] = distances[closer]
        labels[closer] = k
    return labels


def normalize_vector(v: np.ndarray) -> np.ndarray:
    """Normalize a vector in cartesian form

    Args:
        v (np.ndarray): Input vector

    Returns:
        np.ndarray: Normalized vector
    """
    norm = np.linalg.norm(v)
    if norm == 0:
        return np.array(v, dtype=float)  # a copy, as for any other vector
    return v / norm


def clamp_vector(
    v: np.ndarray,
    min_length: float,
    max_length: float,
) -> np.ndarray:
    """Clamp a vector's length between a minimum and maximum value

    Args:
        v (np.ndarray): Input vector
        min_length (float): Minimum length
        max_length (float): Maximum length

    Returns:
        np.ndarray: Clamped vector
    """
    norm = np.linalg.norm(v)
    if norm == 0:
        return np.array(v, dtype=float)  # a copy, as for any other vector
    clamped_norm = clamp(norm, min_length, max_length)
    return v / norm * clamped_norm


def lerp(a: np.ndarray, b: np.ndarray, t: float) -> np.ndarray:
    """Linear interpolation between two vectors

    Args:
        a (np.ndarray): First vector
        b (np.ndarray): Second vector
        t (float): Interpolation factor (0 <= t <= 1)

    Returns:
        np.ndarray: Interpolated vector
    """
    return (1 - t) * a + t * b


def clamp(value: float, min_value: float, max_value: float) -> float:
    """Clamp a value between a minimum and maximum value

    Args:
        value (float): Input value
        min_value (float): Minimum value
        max_value (float): Maximum value

    Returns:
        float: Clamped value
    """
    return max(min_value, min(value, max_value))


def cartesian_to_polar(v: np.ndarray) -> tuple[float, float]:
    """Convert a 2D vector from cartesian to polar coordinates

    Args:
        v (np.ndarray): Input vector in cartesian coordinates
    Returns:
        tuple[float, float]: (radius, angle) in polar coordinates
    """
    radius = np.linalg.norm(v)
    angle = np.arctan2(v[1], v[0])
    return radius, angle


def polar_to_cartesian(radius: float, angle: float) -> np.ndarray:
    """Convert polar coordinates to a 2D cartesian vector

    Args:
        radius (float): Radius in polar coordinates
        angle (float): Angle in polar coordinates

    Returns:
        np.ndarray: Vector in cartesian coordinates
    """
    x = radius * np.cos(angle)
    y = radius * np.sin(angle)
    return np.array([x, y])


def rotate_vector(v: np.ndarray, angle: float) -> np.ndarray:
    """Rotate a 2D vector by a given angle

    Args:
        v (np.ndarray): Input vector
        angle (float): Rotation angle in radians

    Returns:
        np.ndarray: Rotated vector
    """
    rotation_matrix = np.array([[np.cos(angle), -np.sin(angle)],
                                [np.sin(angle), np.cos(angle)]])
    return rotation_matrix @ v


def quantize_vector(v: np.ndarray, n_levels: int) -> np.ndarray:
    """Round the angle of a 2D vector to one of n_levels directions

    The directions are evenly spaced, starting at angle 0.  The length of the
    vector does not change.

    Args:
        v (np.ndarray): Input vector
        n_levels (int): Number of allowed directions

    Returns:
        np.ndarray: Quantized vector
    """
    radius, angle = cartesian_to_polar(v)
    #quantized_radius = round(radius * n_levels) / n_levels
    quantized_angle = round(angle /
                            (2 * np.pi) * n_levels) * (2 * np.pi / n_levels)
    return polar_to_cartesian(radius, quantized_angle)
