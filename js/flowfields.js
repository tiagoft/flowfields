// flowfields.js — p5.js port of the flowfields Python library.
//
// GENERATED from src/flowfields by the port-js skill (.claude/skills/port-js).
// Do not edit by hand: change the Python code and run /port-js again.
//
// source-commit: a6cb481
//
// Not ported yet:     (nothing)
// Python-only:        utils.open_image (use imageToMatrix), MatrixField.plot_figure
//
// Usage: load p5.js, then this file, and build fields inside setup() or later
// (p5 2.x only finishes setting up p5.Vector when the sketch starts).
//
//   const { RotationField, GaussianField, FieldSum } = flowfields;

(function (root) {
  "use strict";

  // ---------------------------------------------------------------------------
  // Helpers shared by the port (no Python counterpart)
  // ---------------------------------------------------------------------------

  /** Makes a 2D p5.Vector. */
  function vec(x, y) {
    return new p5.Vector(x, y);
  }

  /** Accepts a p5.Vector or an [x, y] array and returns a new p5.Vector. */
  function asVector(v) {
    if (Array.isArray(v)) return vec(v[0], v[1]);
    return vec(v.x, v.y);
  }

  /** Rounds half to even, like Python's round(). */
  function roundHalfEven(x) {
    const r = Math.round(x);
    if (Math.abs(x % 1) === 0.5 && r % 2 !== 0) return r - 1;
    return r;
  }

  // ---------------------------------------------------------------------------
  // Random generator — stands in for numpy.random.Generator.
  // Same method names as numpy, so ported code reads the same. The streams are
  // different from numpy's: the same seed gives different numbers in each
  // language.
  // ---------------------------------------------------------------------------

  class Generator {
    constructor(seed) {
      if (seed === undefined || seed === null) {
        seed = Math.floor(Math.random() * 2 ** 32);
      }
      // splitmix32 spreads the seed over the four sfc32 words
      let s = seed >>> 0;
      const next = () => {
        s = (s + 0x9e3779b9) >>> 0;
        let z = s;
        z = Math.imul(z ^ (z >>> 16), 0x85ebca6b);
        z = Math.imul(z ^ (z >>> 13), 0xc2b2ae35);
        return (z ^ (z >>> 16)) >>> 0;
      };
      this._s = [next(), next(), next(), next()];
      this._spare = null;
    }

    /** Uniform float in [0, 1). sfc32. */
    random() {
      const s = this._s;
      const t = (((s[0] + s[1]) >>> 0) + s[3]) >>> 0;
      s[3] = (s[3] + 1) >>> 0;
      s[0] = s[1] ^ (s[1] >>> 9);
      s[1] = (s[2] + (s[2] << 3)) >>> 0;
      s[2] = (s[2] << 21) | (s[2] >>> 11);
      s[2] = (s[2] + t) >>> 0;
      return t / 4294967296;
    }

    /** Uniform float in [low, high). */
    uniform(low = 0.0, high = 1.0) {
      return low + (high - low) * this.random();
    }

    /** Normal float with mean loc and standard deviation scale. Box–Muller. */
    normal(loc = 0.0, scale = 1.0) {
      if (this._spare !== null) {
        const z = this._spare;
        this._spare = null;
        return loc + scale * z;
      }
      let u = 0;
      while (u === 0) u = this.random();
      const v = this.random();
      const r = Math.sqrt(-2.0 * Math.log(u));
      this._spare = r * Math.sin(2 * Math.PI * v);
      return loc + scale * r * Math.cos(2 * Math.PI * v);
    }

    /** Integer in [low, high), or in [0, low) when high is omitted, like numpy. */
    integers(low, high) {
      if (high === undefined || high === null) {
        high = low;
        low = 0;
      }
      return low + Math.floor(this.random() * (high - low));
    }

    /** The integers of range(n) in a random order. */
    permutation(n) {
      return this.choice(n, { size: n, replace: false });
    }

    /**
     * Draws integers from range(n), like numpy's choice(n, size, replace, p).
     * Returns one integer when size is undefined, otherwise an array.
     */
    choice(n, { size, replace = true, p } = {}) {
      if (!p && !replace && size !== undefined) {
        // Uniform without replacement: a partial Fisher–Yates shuffle that
        // only stores the swapped places, so it stays fast for large n
        if (size > n) throw new Error(`cannot take ${size} samples from ${n} without replacement`);
        const swapped = new Map();
        const out = [];
        for (let k = 0; k < size; k++) {
          const j = k + Math.floor(this.random() * (n - k));
          const atJ = swapped.has(j) ? swapped.get(j) : j;
          swapped.set(j, swapped.has(k) ? swapped.get(k) : k);
          out.push(atJ);
        }
        return out;
      }
      const probs = p ? p.slice() : new Array(n).fill(1.0 / n);
      const drawOne = () => {
        const total = probs.reduce((a, b) => a + b, 0);
        let u = this.random() * total;
        let last = -1;
        for (let i = 0; i < n; i++) {
          if (probs[i] <= 0) continue;
          last = i;
          u -= probs[i];
          if (u < 0) return i;
        }
        return last; // only reached through rounding
      };
      if (size === undefined) return drawOne();
      const out = [];
      for (let k = 0; k < size; k++) {
        const i = drawOne();
        out.push(i);
        if (!replace) probs[i] = 0;
      }
      return out;
    }
  }

  /**
   * Like numpy.random.default_rng: a Generator stays as it is, a number is
   * used as a seed, and undefined/null takes a fresh seed.
   */
  function defaultRng(rng) {
    if (rng instanceof Generator) return rng;
    return new Generator(rng);
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/utils.py
  // ---------------------------------------------------------------------------

  /**
   * A field was given options it does not use. Fields accept and ignore
   * unknown options, so one field type can replace another; this warning
   * catches typos. Silence it with flowfields.warnings.unusedArguments = false.
   */
  class UnusedArgumentWarning extends Error {
    constructor(message) {
      super(message);
      this.name = "UnusedArgumentWarning";
    }
  }

  /** Settings for the warnings of the library. */
  const warningSettings = { unusedArguments: true };

  /** Warns, with the call stack, that a field ignores the options in rest. */
  function warnUnusedArguments(field, rest) {
    const names = Object.keys(rest || {});
    if (names.length === 0 || !warningSettings.unusedArguments) return;
    const plural = names.length > 1 ? "s" : "";
    const list = names.map((n) => `'${n}'`).join(", ");
    console.warn(new UnusedArgumentWarning(`${field.constructor.name} ignores the argument${plural} ${list}`));
  }

  function _sqDist(a, b) {
    let s = 0;
    for (let d = 0; d < a.length; d++) {
      const t = a[d] - b[d];
      s += t * t;
    }
    return s;
  }

  /** Throws if a box over which a field stretches a matrix is flat. */
  function checkBox(field, minCorner, maxCorner) {
    if (!(maxCorner.x > minCorner.x && maxCorner.y > minCorner.y)) {
      throw new Error(`${field.constructor.name} needs a box with a width and a height: its corners are ` +
        `[${minCorner.x}, ${minCorner.y}] and [${maxCorner.x}, ${maxCorner.y}]`);
    }
  }

  /** Whether v is an array, or a typed array such as Float32Array. */
  function isArray(v) {
    return Array.isArray(v) || ArrayBuffer.isView(v);
  }

  /** Whether data is an array of rows with at least one value. */
  function isMatrix(data) {
    return Array.isArray(data) && data.length > 0 && isArray(data[0]) && data[0].length > 0;
  }

  /** Index of the nearest center to each point; ties go to the first one. */
  function _nearestCenter(data, centers) {
    return data.map((point) => {
      let best = Infinity;
      let label = 0;
      centers.forEach((center, k) => {
        const d = _sqDist(point, center);
        if (d < best) {
          best = d;
          label = k;
        }
      });
      return label;
    });
  }

  /**
   * k-means++ initialization, then Lloyd's algorithm. data is an array of
   * points (arrays of numbers). Returns [centers, labels].
   *
   * sampleSize: the centers are found from a random sample of the points,
   * then every point goes to its nearest center. A number in (0, 1) is a
   * fraction of the points and an integer from 1 up is a number of points
   * (so, unlike Python's 1.0, 1 means one point); null uses all of them. A
   * number larger than the data warns and uses all the points.
   */
  function kmeans(data, nClusters, rng = null, maxIter = 100, tol = 1e-4, sampleSize = null) {
    rng = defaultRng(rng);
    const nPoints = data.length;
    const nSample = _sampleCount(sampleSize, nPoints);
    const fit = nSample < nPoints
      ? rng.choice(nPoints, { size: nSample, replace: false }).map((i) => data[i])
      : data;
    if (!(nClusters >= 1 && nClusters <= nSample)) {
      throw new Error(`n_clusters must be between 1 and ${nSample}, got ${nClusters}`);
    }
    const [centers, labels] = _lloyd(fit, nClusters, rng, maxIter, tol);
    return [centers, fit === data ? labels : _nearestCenter(data, centers)];
  }

  /** How many of nPoints a kmeans or gmm sampleSize stands for. */
  function _sampleCount(sampleSize, nPoints) {
    if (sampleSize === null || sampleSize === undefined) return nPoints;
    if (typeof sampleSize !== "number" || !(sampleSize > 0)) {
      throw new Error(`sample_size must be a positive number or null, got ${sampleSize}`);
    }
    if (sampleSize < 1) return Math.max(1, roundHalfEven(sampleSize * nPoints));
    if (!Number.isInteger(sampleSize)) {
      throw new Error(`sample_size must be a fraction below 1 or a whole number, got ${sampleSize}`);
    }
    if (sampleSize > nPoints) {
      console.warn(`sample_size ${sampleSize} is larger than the ${nPoints} points, so all of them are used`);
      return nPoints;
    }
    return sampleSize;
  }

  /** k-means++ initialization, then Lloyd's algorithm, as in kmeans. */
  function _lloyd(data, nClusters, rng, maxIter, tol) {
    const nPoints = data.length;
    const nDims = data[0].length;

    // k-means++ initialization
    const centers = [data[rng.integers(nPoints)].slice()];
    const distances = data.map((point) => _sqDist(point, centers[0]));
    for (let k = 1; k < nClusters; k++) {
      const total = distances.reduce((a, b) => a + b, 0);
      let idx;
      if (total > 0) {
        idx = rng.choice(nPoints, { p: distances.map((d) => d / total) });
      } else { // every point is already on a center
        idx = rng.integers(nPoints);
      }
      centers.push(data[idx].slice());
      data.forEach((point, i) => {
        distances[i] = Math.min(distances[i], _sqDist(point, centers[k]));
      });
    }

    // Lloyd's algorithm
    let meanVar = 0;
    for (let d = 0; d < nDims; d++) {
      let m = 0;
      for (const point of data) m += point[d];
      m /= nPoints;
      let v = 0;
      for (const point of data) v += (point[d] - m) ** 2;
      meanVar += v / nPoints;
    }
    const threshold = tol * (meanVar / nDims);
    let labels = _nearestCenter(data, centers);
    for (let iter = 0; iter < maxIter; iter++) {
      const sums = centers.map(() => new Array(nDims).fill(0));
      const counts = new Array(nClusters).fill(0);
      data.forEach((point, i) => {
        counts[labels[i]] += 1;
        for (let d = 0; d < nDims; d++) sums[labels[i]][d] += point[d];
      });
      let moved = 0.0;
      for (let k = 0; k < nClusters; k++) {
        if (counts[k] > 0) {
          const newCenter = sums[k].map((s) => s / counts[k]);
          moved += _sqDist(newCenter, centers[k]);
          centers[k] = newCenter;
        }
      }
      const newLabels = _nearestCenter(data, centers);
      if (newLabels.every((l, i) => l === labels[i])) break;
      labels = newLabels;
      if (moved <= threshold) break;
    }

    return [centers, labels];
  }

  /**
   * Fits a mixture of Gaussians with EM, starting from the clusters of kmeans.
   * data is an array of points (arrays of numbers), and sampleSize works as in
   * kmeans. Returns [weights, means, covariances].
   */
  function gmm(data, nComponents, rng = null, maxIter = 100, tol = 1e-3, sampleSize = null, minVariance = 1e-6) {
    rng = defaultRng(rng);
    const nSample = _sampleCount(sampleSize, data.length);
    if (nSample < data.length) {
      data = rng.choice(data.length, { size: nSample, replace: false }).map((i) => data[i]);
    }
    const nDims = data[0].length;

    const [means, labels] = kmeans(data, nComponents, rng);
    const weights = new Array(nComponents).fill(0);
    const covariances = means.map(() => _scaledIdentity(nDims, minVariance));
    // shares[k][i]: how much of point i belongs to Gaussian k
    let shares = means.map((_, k) => Float64Array.from(labels, (label) => (label === k ? 1 : 0)));
    let previous = -Infinity;
    for (let iter = 0; iter < maxIter; iter++) {
      // Each Gaussian takes the statistics of its share of the points
      for (let k = 0; k < nComponents; k++) {
        const share = shares[k];
        let total = 0;
        for (let i = 0; i < nSample; i++) total += share[i];
        weights[k] = total / nSample;
        if (!(total > 1e-10)) continue;

        const mean = new Array(nDims).fill(0);
        for (let i = 0; i < nSample; i++) {
          for (let d = 0; d < nDims; d++) mean[d] += share[i] * data[i][d];
        }
        for (let d = 0; d < nDims; d++) mean[d] /= total;

        const covariance = _scaledIdentity(nDims, 0);
        for (let i = 0; i < nSample; i++) {
          for (let r = 0; r < nDims; r++) {
            const t = share[i] * (data[i][r] - mean[r]);
            for (let c = 0; c <= r; c++) covariance[r][c] += t * (data[i][c] - mean[c]);
          }
        }
        for (let r = 0; r < nDims; r++) {
          for (let c = 0; c <= r; c++) {
            covariance[r][c] /= total;
            covariance[c][r] = covariance[r][c];
          }
          covariance[r][r] += minVariance;
        }
        means[k] = mean;
        covariances[k] = covariance;
      }

      // Each point is shared among the Gaussians
      shares = means.map((mean, k) => _logDensities(data, mean, covariances[k]));
      const logWeights = weights.map(Math.log); // log(0) = -Infinity: no share
      let likelihood = 0;
      for (let i = 0; i < nSample; i++) {
        let highest = -Infinity;
        for (let k = 0; k < nComponents; k++) {
          shares[k][i] += logWeights[k];
          highest = Math.max(highest, shares[k][i]);
        }
        let total = 0;
        for (let k = 0; k < nComponents; k++) {
          shares[k][i] = Math.exp(shares[k][i] - highest);
          total += shares[k][i];
        }
        for (let k = 0; k < nComponents; k++) shares[k][i] /= total;
        likelihood += highest + Math.log(total);
      }
      likelihood /= nSample;
      if (Math.abs(likelihood - previous) < tol) break;
      previous = likelihood;
    }

    return [weights, means, covariances];
  }

  /** Log of the density of each Gaussian at each point: result[point][gaussian]. */
  function gaussianLogDensities(data, means, covariances) {
    const columns = means.map((mean, k) => _logDensities(data, mean, covariances[k]));
    return data.map((_, i) => columns.map((column) => column[i]));
  }

  /** Log of the density of one Gaussian at each point. */
  function _logDensities(data, mean, covariance) {
    const nDims = mean.length;
    const factor = _cholesky(covariance);
    let constant = nDims * Math.log(2 * Math.PI);
    for (let d = 0; d < nDims; d++) constant += 2 * Math.log(factor[d][d]);
    const result = new Float64Array(data.length);
    const z = new Float64Array(nDims);
    for (let i = 0; i < data.length; i++) {
      // Solves factor * z = point - mean, from the first row down
      let sum = constant;
      for (let r = 0; r < nDims; r++) {
        let t = data[i][r] - mean[r];
        for (let c = 0; c < r; c++) t -= factor[r][c] * z[c];
        z[r] = t / factor[r][r];
        sum += z[r] * z[r];
      }
      result[i] = -0.5 * sum;
    }
    return result;
  }

  /** Lower triangular L with L * transpose(L) = matrix, like np.linalg.cholesky. */
  function _cholesky(matrix) {
    const n = matrix.length;
    const factor = _scaledIdentity(n, 0);
    for (let r = 0; r < n; r++) {
      for (let c = 0; c <= r; c++) {
        let t = matrix[r][c];
        for (let d = 0; d < c; d++) t -= factor[r][d] * factor[c][d];
        if (r !== c) {
          factor[r][c] = t / factor[c][c];
        } else {
          if (!(t > 0)) throw new Error("Matrix is not positive definite");
          factor[r][r] = Math.sqrt(t);
        }
      }
    }
    return factor;
  }

  /** value * np.eye(n), as an array of rows. */
  function _scaledIdentity(n, value) {
    return Array.from({ length: n }, (_, r) => Array.from({ length: n }, (__, c) => (r === c ? value : 0)));
  }

  /** Normalize a vector. A zero vector is returned unchanged. */
  function normalizeVector(v) {
    const norm = v.mag();
    if (norm === 0) return v.copy();
    return p5.Vector.div(v, norm);
  }

  /** Clamp a vector's length between minLength and maxLength. */
  function clampVector(v, minLength, maxLength) {
    const norm = v.mag();
    if (norm === 0) return v.copy();
    const clampedNorm = clamp(norm, minLength, maxLength);
    return p5.Vector.mult(v, clampedNorm / norm);
  }

  /** Linear interpolation between two vectors. */
  function lerp(a, b, t) {
    return p5.Vector.add(p5.Vector.mult(a, 1 - t), p5.Vector.mult(b, t));
  }

  /** Clamp a value between minValue and maxValue. */
  function clamp(value, minValue, maxValue) {
    return Math.max(minValue, Math.min(value, maxValue));
  }

  /** Returns [radius, angle] of a 2D vector. */
  function cartesianToPolar(v) {
    const radius = v.mag();
    const angle = Math.atan2(v.y, v.x);
    return [radius, angle];
  }

  /** Converts polar coordinates to a 2D vector. */
  function polarToCartesian(radius, angle) {
    return vec(radius * Math.cos(angle), radius * Math.sin(angle));
  }

  /** Rotate a 2D vector by angle radians. */
  function rotateVector(v, angle) {
    const c = Math.cos(angle);
    const s = Math.sin(angle);
    return vec(c * v.x - s * v.y, s * v.x + c * v.y);
  }

  /** Round the angle of a 2D vector to one of nLevels directions. */
  function quantizeVector(v, nLevels) {
    const [radius, angle] = cartesianToPolar(v);
    const quantizedAngle =
      roundHalfEven((angle / (2 * Math.PI)) * nLevels) * ((2 * Math.PI) / nLevels);
    return polarToCartesian(radius, quantizedAngle);
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/scalar_fields/base.py
  // ---------------------------------------------------------------------------

  /** Abstract base class for scalar fields. Subclasses implement at(x). */
  class ScalarField {
    constructor(options = {}) {
      warnUnusedArguments(this, options);
    }

    at(x) {
      throw new Error("Subclasses should implement this method.");
    }
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/scalar_fields/constant.py
  // ---------------------------------------------------------------------------

  /** f(x) = value */
  class ConstantField extends ScalarField {
    constructor({ value = 1.0, ...rest } = {}) {
      super();
      warnUnusedArguments(this, rest);
      this.value = value;
    }

    at(x) {
      return this.value;
    }
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/scalar_fields/gaussian.py
  // ---------------------------------------------------------------------------

  /** f(x) = scale * exp(-||x - center||^2 / (2 * sigma^2)) */
  class GaussianField extends ScalarField {
    constructor({ center, sigma = 1.0, scale = 1.0, ...rest }) {
      super();
      warnUnusedArguments(this, rest);
      if (sigma === 0) throw new Error("GaussianField needs a sigma other than 0");
      this.center = asVector(center);
      this.sigma = sigma;
      this.scale = scale;
    }

    at(x) {
      const d = p5.Vector.sub(x, this.center);
      return this.scale * Math.exp(-d.magSq() / (2 * this.sigma ** 2));
    }
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/scalar_fields/box.py
  // ---------------------------------------------------------------------------

  /** insideValue inside the box (borders included), outsideValue elsewhere. */
  class BoxField extends ScalarField {
    constructor({ minCorner, maxCorner, insideValue = 1.0, outsideValue = 0.0, ...rest }) {
      super();
      warnUnusedArguments(this, rest);
      const a = asVector(minCorner);
      const b = asVector(maxCorner);
      this.minCorner = vec(Math.min(a.x, b.x), Math.min(a.y, b.y));
      this.maxCorner = vec(Math.max(a.x, b.x), Math.max(a.y, b.y));
      this.insideValue = insideValue;
      this.outsideValue = outsideValue;
    }

    at(x) {
      if (
        x.x >= this.minCorner.x && x.y >= this.minCorner.y &&
        x.x <= this.maxCorner.x && x.y <= this.maxCorner.y
      ) {
        return this.insideValue;
      }
      return this.outsideValue;
    }
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/scalar_fields/matrix.py
  // ---------------------------------------------------------------------------

  /**
   * Bilinear interpolation of a matrix (array of rows) over a box. The first
   * row is at the top of the box (highest y). The field is 0 outside the box.
   */
  class MatrixField extends ScalarField {
    constructor({ minCorner, maxCorner, data, normalize = false, ...rest }) {
      super();
      warnUnusedArguments(this, rest);
      const a = asVector(minCorner);
      const b = asVector(maxCorner);
      this.minCorner = vec(Math.min(a.x, b.x), Math.min(a.y, b.y));
      this.maxCorner = vec(Math.max(a.x, b.x), Math.max(a.y, b.y));
      checkBox(this, this.minCorner, this.maxCorner);
      if (!isMatrix(data) || typeof data[0][0] !== "number") {
        throw new Error(`${this.constructor.name} needs a 2D array of values, such as imageToMatrix(img, "L")`);
      }
      this.data = data;
      this.normalize = normalize;
      if (this.normalize) {
        let lo = Infinity;
        for (const row of this.data) for (const v of row) lo = Math.min(lo, v);
        this.data = this.data.map((row) => row.map((v) => v - lo));
        let hi = -Infinity;
        for (const row of this.data) for (const v of row) hi = Math.max(hi, v);
        if (hi > 0) this.data = this.data.map((row) => row.map((v) => v / hi));
      }
    }

    _inside(x) {
      return (
        x.x >= this.minCorner.x && x.y >= this.minCorner.y &&
        x.x <= this.maxCorner.x && x.y <= this.maxCorner.y
      );
    }

    _interpolate(x) {
      const tx = clamp((x.x - this.minCorner.x) / (this.maxCorner.x - this.minCorner.x), 0.0, 1.0);
      const ty = clamp((x.y - this.minCorner.y) / (this.maxCorner.y - this.minCorner.y), 0.0, 1.0);
      // data is indexed [row][col]: row grows downward (cartesian y, flipped)
      // and col grows rightward (cartesian x).
      const r = (1.0 - ty) * (this.data.length - 1);
      const c = tx * (this.data[0].length - 1);
      const r0 = Math.floor(r), r1 = Math.ceil(r);
      const c0 = Math.floor(c), c1 = Math.ceil(c);
      const wr = r - r0, wc = c - c0;
      const v00 = this.data[r0][c0];
      const v01 = this.data[r0][c1];
      const v10 = this.data[r1][c0];
      const v11 = this.data[r1][c1];
      return (
        (1 - wr) * (1 - wc) * v00 +
        (1 - wr) * wc * v01 +
        wr * (1 - wc) * v10 +
        wr * wc * v11
      );
    }

    at(x) {
      if (this._inside(x)) return this._interpolate(x);
      return 0.0;
    }
  }

  /** A MatrixField multiplied by a Gaussian centred on its box. */
  class KernelProbabilisticMatrixField extends MatrixField {
    constructor({ minCorner, maxCorner, data, normalize = false, sigma = 1.0, ...rest }) {
      if (sigma === 0) throw new Error("KernelProbabilisticMatrixField needs a sigma other than 0");
      super({ minCorner, maxCorner, data, normalize });
      warnUnusedArguments(this, rest);
      this.sigma = sigma;
    }

    at(x) {
      const center = p5.Vector.add(this.minCorner, this.maxCorner).div(2);
      const distance = p5.Vector.sub(x, center).mag();
      const weight = Math.exp(-0.5 * (distance / this.sigma) ** 2);
      return weight * super.at(x);
    }
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/vector_fields/base.py
  // ---------------------------------------------------------------------------

  /** Abstract base class for 2D vector fields. Subclasses implement at(x). */
  class FlowField {
    constructor(options = {}) {
      warnUnusedArguments(this, options);
    }

    at(x) {
      throw new Error("Subclasses should implement this method.");
    }
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/vector_fields/weights.py
  // ---------------------------------------------------------------------------

  /** Throws unless there is one weight per field, each a number or a ScalarField. */
  function checkWeights(owner, fields, weights) {
    if (weights === null) return;
    const name = owner.constructor.name;
    if (weights.length !== fields.length) {
      throw new Error(`${name} needs one weight per field: got ${weights.length} weights for ${fields.length} fields`);
    }
    weights.forEach((weight, idx) => {
      if (typeof weight !== "number" && !(weight instanceof ScalarField)) {
        throw new Error(`${name} weights must be numbers or ScalarField instances: weight ${idx} is a ${typeof weight}`);
      }
    });
  }

  /** Throws if there are no fields to choose from. */
  function checkFields(owner, fields) {
    if (fields.length === 0) throw new Error(`${owner.constructor.name} needs at least one field`);
  }

  /** Throws unless a weight can be used as a selection probability. */
  function checkChoiceWeight(value, idx) {
    if (!(value >= 0 && value < Infinity)) {
      throw new Error(`FieldSelect weights must be finite and not negative: weight ${idx} is ${value}`);
    }
  }

  /** Evaluates a weight that is either a number or a ScalarField. */
  function weightAt(weight, x) {
    return weight instanceof ScalarField ? weight.at(x) : weight;
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/vector_fields/rotation.py
  // ---------------------------------------------------------------------------

  /** v(x) = direction * [-r_y, r_x], r = x - center */
  class RotationField extends FlowField {
    constructor({ center, direction = 1, normalize = true, ...rest }) {
      super();
      warnUnusedArguments(this, rest);
      this.center = asVector(center);
      this.direction = direction;
      this.normalize = normalize;
    }

    at(x) {
      const r = p5.Vector.sub(x, this.center);
      let y = vec(-r.y * this.direction, r.x * this.direction);
      if (this.normalize) y = normalizeVector(y);
      return y;
    }
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/vector_fields/expansion.py
  // ---------------------------------------------------------------------------

  /** v(x) = direction * (x - center) */
  class ExpansionField extends FlowField {
    constructor({ center, direction = 1, normalize = true, ...rest }) {
      super();
      warnUnusedArguments(this, rest);
      this.center = asVector(center);
      this.direction = direction;
      this.normalize = normalize;
    }

    at(x) {
      let y = p5.Vector.sub(x, this.center).mult(this.direction);
      if (this.normalize) y = normalizeVector(y);
      return y;
    }
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/vector_fields/noise.py
  // ---------------------------------------------------------------------------

  /** A fresh random vector at every call, regardless of x. */
  class NoiseField extends FlowField {
    constructor({ normalize = true, distribution = "gaussian", rng, ...rest } = {}) {
      super();
      warnUnusedArguments(this, rest);
      if (distribution !== "gaussian" && distribution !== "uniform") {
        throw new Error(`Unknown distribution: ${distribution}`);
      }
      this.normalize = normalize;
      this.distribution = distribution;
      this.rng = defaultRng(rng);
    }

    at(x) {
      let noise;
      if (this.distribution === "gaussian") {
        noise = vec(this.rng.normal(), this.rng.normal());
      } else {
        noise = vec(this.rng.uniform(-1.0, 1.0), this.rng.uniform(-1.0, 1.0));
      }
      if (this.normalize) noise = normalizeVector(noise);
      return noise;
    }
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/vector_fields/perlin.py
  // ---------------------------------------------------------------------------

  const TABLE_SIZE = 256;

  /**
   * v(x) = [noise_0(x / scale), noise_1(x / scale + 1/2)], two Perlin noises.
   * Ken Perlin, "An Image Synthesizer", 1985, https://doi.org/10.1145/325165.325247
   * and "Improving Noise", 2002, https://doi.org/10.1145/566654.566636
   */
  class PerlinField extends FlowField {
    constructor({ scale = 1.0, normalize = true, rng, ...rest } = {}) {
      super();
      warnUnusedArguments(this, rest);
      if (!(scale > 0)) throw new Error(`PerlinField needs a scale above 0, got ${scale}`);
      this.scale = scale;
      this.normalize = normalize;
      this.rng = defaultRng(rng);
      // One table of each kind for each coordinate of the output
      this.permutations = [0, 1].map(() => this.rng.permutation(TABLE_SIZE));
      this.angles = [0, 1].map(() =>
        Array.from({ length: TABLE_SIZE }, () => this.rng.uniform(0.0, 2 * Math.PI)));
    }

    at(x) {
      const px = x.x / this.scale;
      const py = x.y / this.scale;
      let v = vec(this._noise(0, px, py), this._noise(1, px + 0.5, py + 0.5));
      if (this.normalize) v = normalizeVector(v);
      return v;
    }

    /** Perlin noise number k at the point (px, py) of the grid. */
    _noise(k, px, py) {
      const col = Math.floor(px);
      const row = Math.floor(py);
      const dx = px - col;
      const dy = py - row;
      const mix = (a, b, t) => a * (1 - t) + b * t; // lerp() is for vectors
      const u = this._fade(dx);
      const bottom = mix(this._corner(k, col, row, dx, dy),
        this._corner(k, col + 1, row, dx - 1, dy), u);
      const top = mix(this._corner(k, col, row + 1, dx, dy - 1),
        this._corner(k, col + 1, row + 1, dx - 1, dy - 1), u);
      return mix(bottom, top, this._fade(dy));
    }

    /** Dot product of the gradient at a corner and the offset from it. */
    _corner(k, col, row, dx, dy) {
      // Never negative, like Python's %
      const wrap = (i) => ((i % TABLE_SIZE) + TABLE_SIZE) % TABLE_SIZE;
      const permutation = this.permutations[k];
      const index = permutation[wrap(permutation[wrap(col)] + row)];
      const angle = this.angles[k][index];
      return Math.cos(angle) * dx + Math.sin(angle) * dy;
    }

    /** 6t^5 - 15t^4 + 10t^3 */
    _fade(t) {
      return t * t * t * (t * (6 * t - 15) + 10);
    }
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/vector_fields/sum.py
  // ---------------------------------------------------------------------------

  /** v(x) = sum_i w_i(x) * F_i(x) */
  class FieldSum extends FlowField {
    constructor({ fields, weights = null, normalize = true, ...rest }) {
      super();
      warnUnusedArguments(this, rest);
      checkWeights(this, fields, weights);
      this.listOfFields = fields;
      this.weights = weights;
      this.normalize = normalize;
    }

    at(x) {
      let y = vec(0, 0);
      this.listOfFields.forEach((field, idx) => {
        const y_ = field.at(x).copy();
        if (this.weights !== null) y_.mult(weightAt(this.weights[idx], x));
        y.add(y_);
      });
      if (this.normalize) y = normalizeVector(y);
      return y;
    }
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/vector_fields/max.py
  // ---------------------------------------------------------------------------

  /** v(x) = F_i*(x), i* = argmax_i w_i(x) (first one on ties) */
  class FieldMax extends FlowField {
    constructor({ fields, weights = null, normalize = true, ...rest }) {
      super();
      warnUnusedArguments(this, rest);
      checkFields(this, fields);
      checkWeights(this, fields, weights);
      this.listOfFields = fields;
      this.weights = weights;
      this.normalize = normalize;
    }

    at(x) {
      let best = 0;
      let bestValue = -Infinity;
      this.listOfFields.forEach((field, idx) => {
        const value = this.weights !== null ? weightAt(this.weights[idx], x) : 1.0;
        if (value > bestValue) {
          bestValue = value;
          best = idx;
        }
      });
      let y = this.listOfFields[best].at(x);
      if (this.normalize) y = normalizeVector(y);
      return y;
    }
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/vector_fields/select.py
  // ---------------------------------------------------------------------------

  /**
   * p_i(x) ∝ w_i(x)^(1 / (1 + T)); with probability changeIdProb per call,
   * one field is drawn, with a transition over lerpLen calls. The weights only
   * choose the field: they do not scale its vectors.
   */
  class FieldSelect extends FlowField {
    constructor({
      fields, weights = null, changeIdProb = 0.1, temperature = 0.0,
      normalize = true, lerpLen = 0, rng,
      ...rest
    }) {
      super();
      warnUnusedArguments(this, rest);
      checkFields(this, fields);
      checkWeights(this, fields, weights);
      if (weights !== null) {
        weights.forEach((weight, idx) => {
          if (!(weight instanceof ScalarField)) checkChoiceWeight(weight, idx);
        });
      }
      this.listOfFields = fields;
      this.weights = weights;
      this.changeIdProb = changeIdProb;
      this.normalize = normalize;
      this.temperature = temperature;
      this.lerpLen = lerpLen;
      this.lerpCount = 0;
      this.rng = defaultRng(rng);

      // The first field is drawn on the first call, where the weights can
      // be evaluated
      this.lastIdx = null;
      this.currentField = null;
      this.nextField = null;
    }

    /** Draws the index of the field to activate. */
    selectIndex(x = null) {
      const magnitudes = this.listOfFields.map((_, idx) => {
        if (this.weights === null || x === null) return 1.0;
        const value = weightAt(this.weights[idx], x);
        checkChoiceWeight(value, idx);
        return value;
      });
      const total = magnitudes.reduce((a, b) => a + b, 0);
      // If every weight is zero here, fall back to a uniform choice
      let p = total > 0
        ? magnitudes.map((m) => m / total)
        : magnitudes.map(() => 1.0 / magnitudes.length);
      // Higher temperature makes the distribution more uniform
      if (this.temperature > 0) {
        p = p.map((v) => v ** (1.0 / (1.0 + this.temperature)));
        const sum = p.reduce((a, b) => a + b, 0);
        p = p.map((v) => v / sum);
      }
      return this.rng.choice(this.listOfFields.length, { p });
    }

    at(x) {
      if ((this.lastIdx === null || this.rng.random() < this.changeIdProb) && this.lerpCount === 0) {
        this.lastIdx = this.selectIndex(x);
        // No weights here: they choose the field, but do not scale it
        this.nextField = new FieldSum({ fields: [this.listOfFields[this.lastIdx]] });
        this.lerpCount = 0;
        if (this.currentField === null) this.currentField = this.nextField; // first call: no transition
      }

      let y;
      if (this.currentField === this.nextField) {
        y = this.currentField.at(x);
      } else if (this.lerpCount < this.lerpLen) {
        const t = this.lerpCount / this.lerpLen;
        y = p5.Vector.mult(this.currentField.at(x), 1 - t).add(p5.Vector.mult(this.nextField.at(x), t));
        this.lerpCount += 1;
      } else {
        // The transition is over: the new field is used from this call on
        this.currentField = this.nextField;
        this.lerpCount = 0;
        y = this.currentField.at(x);
      }

      if (this.normalize) y = normalizeVector(y);
      return y;
    }
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/color_fields/base.py
  // ---------------------------------------------------------------------------

  /** Abstract base: at(x) returns an [r, g, b] color. */
  class ColorField {
    constructor(options = {}) {
      warnUnusedArguments(this, options);
    }

    at(x) {
      throw new Error("ColorField is an abstract class and cannot be called directly.");
    }
  }

  // ---------------------------------------------------------------------------
  // src/flowfields/color_fields/matrixcolorfield.py
  // ---------------------------------------------------------------------------

  /**
   * backend "kmeans": p_k(x) ∝ exp(z_k(x) / temperature), z_k(x) = fraction of
   * the window's pixels in palette color k.
   * backend "gmm": color ~ Normal(mean_k, stdScale^2 * cov_k), where k is the
   * Gaussian with the highest likelihood for the pixel at x. stdScale can be
   * changed at any time.
   * colorSpace ("rgb" or "hsv") is where the colors are grouped; the image and
   * the returned colors are always RGB. data is an array of rows of [r, g, b], as from
   * imageToMatrix(img, "RGB"); the first row is at the top of the box (highest y).
   */
  class MatrixColorField extends ColorField {
    constructor({
      minCorner, maxCorner, data, nColors, randomState = 0, kernelSize = 0.05,
      temperature = 1.0, rng, sampleSize = MatrixColorField.DEFAULT_SAMPLE_SIZE,
      colorSpace = "rgb", backend = "kmeans", stdScale = 1.0,
      ...rest
    }) {
      super();
      warnUnusedArguments(this, rest);
      const a = asVector(minCorner);
      const b = asVector(maxCorner);
      this.minCorner = vec(Math.min(a.x, b.x), Math.min(a.y, b.y));
      this.maxCorner = vec(Math.max(a.x, b.x), Math.max(a.y, b.y));
      checkBox(this, this.minCorner, this.maxCorner);
      if (!isMatrix(data) || !isArray(data[0][0]) || data[0][0].length !== 3) {
        throw new Error("MatrixColorField needs an array of rows of [r, g, b] colors");
      }
      if (!(temperature >= 0)) throw new Error(`temperature must be 0 or more, got ${temperature}`);
      if (!["rgb", "hsv"].includes(colorSpace)) throw new Error(`Unknown color_space: ${colorSpace}`);
      if (!["kmeans", "gmm"].includes(backend)) throw new Error(`Unknown backend: ${backend}`);
      if (!(stdScale >= 0)) throw new Error(`std_scale must be 0 or more, got ${stdScale}`);
      const unused = backend === "gmm"
        ? { kernelSize: kernelSize !== 0.05, temperature: temperature !== 1.0 }
        : { stdScale: stdScale !== 1.0 };
      for (const [name, changed] of Object.entries(unused)) {
        if (changed && warningSettings.unusedArguments) {
          console.warn(new UnusedArgumentWarning(`MatrixColorField ignores ${name} with backend="${backend}"`));
        }
      }
      this.data = data;
      this.nColors = nColors;
      this.randomState = randomState;
      this.kernelSize = kernelSize;
      this.temperature = temperature;
      this.rng = defaultRng(rng);
      this.sampleSize = sampleSize;
      this.colorSpace = colorSpace;
      this.backend = backend;
      this.stdScale = stdScale;

      // The default sampleSize uses all the pixels of a small image without a
      // warning
      const h = data.length;
      const w = data[0].length;
      if (sampleSize === MatrixColorField.DEFAULT_SAMPLE_SIZE && h * w <= sampleSize) sampleSize = null;
      this._h = h;
      this._w = w;
      let pixels = data.flat();
      this._white = 1.0; // the highest value of a channel, where it matters
      if (colorSpace === "hsv" || backend === "gmm") {
        let highest = 0;
        for (const pixel of pixels) {
          for (const v of pixel) {
            if (!(v >= 0 && v <= 255)) {
              throw new Error('color_space="hsv" and backend="gmm" need colors from 0 to 1 or from 0 to 255');
            }
            highest = Math.max(highest, v);
          }
        }
        this._white = highest > 1 ? 255.0 : 1.0;
        pixels = pixels.map((pixel) => Array.from(pixel, (v) => v / this._white));
      }
      if (colorSpace === "hsv") pixels = pixels.map(_rgbToHsvCylinder);

      if (backend === "gmm") {
        const [, means, covariances] = gmm(pixels, nColors, this.randomState, 100, 1e-3, sampleSize);
        this.means = means;
        this.palette = means.map((mean) => this._toRgb(mean));
        // The Gaussian of every pixel, and the matrices that turn independent
        // normal draws into draws from each Gaussian
        const densities = means.map((mean, k) => _logDensities(pixels, mean, covariances[k]));
        this.labels = Array.from({ length: h }, (_, r) => Array.from({ length: w }, (__, c) => {
          const i = r * w + c;
          let best = 0;
          for (let k = 1; k < nColors; k++) if (densities[k][i] > densities[best][i]) best = k;
          return best;
        }));
        this.factors = covariances.map(_cholesky);
        return;
      }

      // The palette: the nColors centers of the image's pixels, and the
      // palette color of every pixel
      const [centers, labels] = kmeans(pixels, nColors, this.randomState, 100, 1e-4, sampleSize);
      this.palette = colorSpace === "hsv"
        ? centers.map((center) => _hsvCylinderToRgb(center).map((v) => v * this._white))
        : centers;

      // One integral image (2D prefix sum) per palette color, so windowed
      // pixel counts can be looked up in O(1) on every getProbs call.
      this.integralImages = [];
      for (let k = 0; k < nColors; k++) {
        const ii = new Int32Array((h + 1) * (w + 1));
        for (let r = 0; r < h; r++) {
          let rowSum = 0;
          for (let c = 0; c < w; c++) {
            rowSum += labels[r * w + c] === k ? 1 : 0;
            ii[(r + 1) * (w + 1) + (c + 1)] = ii[r * (w + 1) + (c + 1)] + rowSum;
          }
        }
        this.integralImages.push(ii);
      }
    }

    /** [row, column] of the pixel at x; points outside use the nearest point inside. */
    _pixel(x) {
      const tx = clamp((x.x - this.minCorner.x) / (this.maxCorner.x - this.minCorner.x), 0.0, 1.0);
      const ty = clamp((x.y - this.minCorner.y) / (this.maxCorner.y - this.minCorner.y), 0.0, 1.0);
      // Rows grow downward and y grows upward, as in MatrixField
      return [Math.trunc((1.0 - ty) * (this._h - 1)), Math.trunc(tx * (this._w - 1))];
    }

    /** RGB color, in the range of the image, of a point of the mixture's space. */
    _toRgb(point) {
      if (this.colorSpace === "hsv") {
        // Only the value: the conversion limits the saturation
        point = _hsvCylinderToRgb([point[0], point[1], clamp(point[2], 0.0, 1.0)]);
      }
      return point.map((v) => clamp(v, 0.0, 1.0) * this._white);
    }

    /**
     * Probability of each palette color at x. With backend "gmm", 1 for the
     * Gaussian of the pixel at x and 0 for the others.
     */
    getProbs(x) {
      const [centerY, centerX] = this._pixel(x);
      if (this.backend === "gmm") {
        return this.means.map((_, k) => (k === this.labels[centerY][centerX] ? 1.0 : 0.0));
      }

      const h = this._h, w = this._w;
      const halfK = Math.trunc(this.kernelSize * Math.max(w, h) / 2);
      const xMin = Math.max(centerX - halfK, 0);
      const xMax = Math.min(centerX + halfK + 1, w);
      const yMin = Math.max(centerY - halfK, 0);
      const yMax = Math.min(centerY + halfK + 1, h);

      const at = (ii, r, c) => ii[r * (w + 1) + c];
      let z = this.integralImages.map((ii) =>
        at(ii, yMax, xMax) - at(ii, yMin, xMax) - at(ii, yMax, xMin) + at(ii, yMin, xMin));
      // Fraction of the window in each color
      const zSum = z.reduce((a, b) => a + b, 0);
      z = z.map((v) => v / zSum);
      const zMax = Math.max(...z);
      let probs = this.temperature === 0
        ? z.map((v) => (v === zMax ? 1.0 : 0.0)) // the limit: only the most common color
        // Subtracting first keeps the division from overflowing to NaN
        : z.map((v) => Math.exp((v - zMax) / this.temperature));
      const pSum = probs.reduce((a, b) => a + b, 0);
      probs = probs.map((v) => v / pSum);
      return probs;
    }

    /** Draws a color for x and returns it as [r, g, b]. */
    at(x) {
      if (this.backend === "gmm") {
        const [row, col] = this._pixel(x);
        const k = this.labels[row][col];
        const z = [this.rng.normal(), this.rng.normal(), this.rng.normal()];
        return this._toRgb(this.means[k].map((m, r) =>
          m + this.stdScale * this.factors[k][r].reduce((sum, f, c) => sum + f * z[c], 0)));
      }
      const probs = this.getProbs(x);
      const sample = this.rng.choice(this.nColors, { p: probs });
      return this.palette[sample].slice();
    }
  }
  MatrixColorField.DEFAULT_SAMPLE_SIZE = 10000;

  /** An RGB color in [0, 1] as the point [s cos h, s sin h, v]. */
  function _rgbToHsvCylinder([r, g, b]) {
    const value = Math.max(r, g, b);
    const chroma = value - Math.min(r, g, b);
    if (chroma === 0) return [0, 0, value]; // grays, including black
    const saturation = chroma / value;
    let sector; // the hue, from 0 to 6 around the circle
    if (value === r) sector = (g - b) / chroma;
    else if (value === g) sector = (b - r) / chroma + 2;
    else sector = (r - g) / chroma + 4;
    const hue = sector * Math.PI / 3;
    return [saturation * Math.cos(hue), saturation * Math.sin(hue), value];
  }

  /** Inverse of _rgbToHsvCylinder. */
  function _hsvCylinderToRgb([px, py, value]) {
    const saturation = Math.min(Math.hypot(px, py), 1.0);
    const sector = Math.atan2(py, px) * 3 / Math.PI;
    return [5, 3, 1].map((offset) => { // red, green, blue
      const k = (offset + sector + 6) % 6;
      return value * (1 - saturation * clamp(Math.min(k, 4 - k), 0, 1));
    });
  }

  // ---------------------------------------------------------------------------
  // p5 extras (no Python counterpart)
  // ---------------------------------------------------------------------------

  /**
   * Turns a loaded p5.Image into a matrix of floats in [0, 1], the JS
   * counterpart of utils.open_image. mode "L" gives an array of rows of
   * grayscale values (same weights as Pillow), and "RGB" gives rows of
   * [r, g, b].
   */
  function imageToMatrix(img, mode = "RGB") {
    img.loadPixels();
    const d = img.pixelDensity ? img.pixelDensity() : 1;
    const w = img.width * d;
    const h = img.height * d;
    const rows = [];
    for (let j = 0; j < h; j++) {
      const row = [];
      for (let i = 0; i < w; i++) {
        const k = 4 * (j * w + i);
        const r = img.pixels[k], g = img.pixels[k + 1], b = img.pixels[k + 2];
        if (mode === "L") {
          row.push(Math.round((r * 299 + g * 587 + b * 114) / 1000) / 255);
        } else {
          row.push([r / 255, g / 255, b / 255]);
        }
      }
      rows.push(row);
    }
    return rows;
  }

  const flowfields = {
    // random
    Generator, defaultRng,
    // utils
    normalizeVector, clampVector, lerp, clamp, cartesianToPolar,
    polarToCartesian, rotateVector, quantizeVector, kmeans, gmm,
    gaussianLogDensities,
    UnusedArgumentWarning, warnUnusedArguments, warnings: warningSettings,
    // scalar fields
    ScalarField, ConstantField, GaussianField, BoxField, MatrixField,
    KernelProbabilisticMatrixField,
    // vector fields
    FlowField, RotationField, ExpansionField, NoiseField, PerlinField,
    FieldSum, FieldMax, FieldSelect,
    // color fields
    ColorField, MatrixColorField,
    // p5 extras
    vec, asVector, imageToMatrix,
  };

  root.flowfields = flowfields;
  if (typeof module !== "undefined" && module.exports) module.exports = flowfields;
})(typeof globalThis !== "undefined" ? globalThis : this);
