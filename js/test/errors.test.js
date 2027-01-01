// Mistakes that used to give NaN or silently wrong results, the same checks
// as tests/test_errors.py.
const test = require("node:test");
const assert = require("node:assert/strict");
const { load } = require("./load");

const { p5, flowfields: ff, close } = load();
test.after(close);

const v = (x, y) => new p5.Vector(x, y);
const ROT = new ff.RotationField({ center: [0, 0] });
const EXP = new ff.ExpansionField({ center: [1, 0] });
const GAUSS = new ff.GaussianField({ center: [0, 0] });
const GRAY = [[0, 1, 2], [3, 4, 5]];
const COLOR = GRAY.map((row) => row.map((g) => [g / 5, 0, 0]));
const box = { minCorner: [0, 0], maxCorner: [1, 1] };
const throws = (f, message) => assert.throws(f, (e) => message.test(e.message));

for (const name of ["FieldSum", "FieldMax", "FieldSelect"]) {
  test(`${name} needs one weight per field`, () => {
    for (const weights of [[], [1], [1, 2, 3], [GAUSS]]) {
      throws(() => new ff[name]({ fields: [ROT, EXP], weights }), new RegExp(`${name} needs one weight per field`));
    }
  });

  test(`${name} refuses weights that are not numbers or scalar fields`, () => {
    for (const bad of [() => 1, "1", null, undefined, ROT, [1]]) {
      throws(() => new ff[name]({ fields: [ROT, EXP], weights: [1, bad] }), /weight 1 is a/);
    }
  });

  test(`${name} accepts valid weights`, () => {
    for (const weights of [null, undefined, [1, 2], [GAUSS, 0.5]]) {
      const y = new ff[name]({ fields: [ROT, EXP], weights }).at(v(0.3, 0.4));
      assert.ok(Math.abs(y.mag() - 1) < 1e-12);
    }
  });
}

test("FieldMax and FieldSelect need a field", () => {
  throws(() => new ff.FieldMax({ fields: [] }), /at least one field/);
  throws(() => new ff.FieldSelect({ fields: [] }), /at least one field/);
  assert.equal(new ff.FieldSum({ fields: [] }).at(v(1, 2)).mag(), 0);
});

test("FieldSelect refuses weights that are not probabilities", () => {
  for (const bad of [-1, NaN, Infinity]) {
    throws(() => new ff.FieldSelect({ fields: [ROT, EXP], weights: [1, bad] }), /weight 1 is/);
    const f = new ff.FieldSelect({ fields: [ROT, EXP], weights: [1, new ff.ConstantField({ value: bad })], rng: 0 });
    throws(() => f.at(v(0.3, 0.4)), /weight 1 is/);
  }
});

test("FieldSum and FieldMax keep negative weights", () => {
  const y = new ff.FieldSum({ fields: [ROT], weights: [-1] }).at(v(1, 0));
  assert.ok(Math.abs(y.x) < 1e-12 && Math.abs(y.y + 1) < 1e-12);
  assert.ok(new ff.FieldMax({ fields: [ROT, EXP], weights: [-2, -1] }).at(v(3, 0)).x > 0.99);
});

test("flat boxes", () => {
  for (const maxCorner of [[1, 0], [0, 1], [0, 0], [NaN, 1]]) {
    const minCorner = [0, 0];
    throws(() => new ff.MatrixField({ minCorner, maxCorner, data: GRAY }), /width and a height/);
    throws(() => new ff.KernelProbabilisticMatrixField({ minCorner, maxCorner, data: GRAY }), /width and a height/);
    throws(() => new ff.MatrixColorField({ minCorner, maxCorner, data: COLOR, nColors: 2 }), /width and a height/);
  }
});

test("shapes of the data", () => {
  for (const data of [COLOR, [1, 2], [], [[]], undefined]) {
    throws(() => new ff.MatrixField({ ...box, data }), /2D array/);
    throws(() => new ff.KernelProbabilisticMatrixField({ ...box, data }), /2D array/);
  }
  for (const data of [GRAY, GRAY.map((row) => row.map((g) => [g, g, g, 1])), [], undefined]) {
    throws(() => new ff.MatrixColorField({ ...box, data, nColors: 2 }), /MatrixColorField needs/);
  }
});

test("sigma 0", () => {
  throws(() => new ff.GaussianField({ center: [0, 0], sigma: 0 }), /sigma/);
  throws(() => new ff.KernelProbabilisticMatrixField({ ...box, data: GRAY, sigma: 0 }), /sigma/);
});

test("temperatures of MatrixColorField", () => {
  for (const temperature of [-0.1, NaN]) {
    throws(() => new ff.MatrixColorField({ ...box, data: COLOR, nColors: 2, temperature }), /temperature/);
  }
  const image = (split) => Array.from({ length: 10 }, () => Array.from({ length: 10 }, (_, c) => (c < split ? [0, 0, 0] : [1, 1, 1])));
  const make = (split, temperature) =>
    new ff.MatrixColorField({ ...box, data: image(split), nColors: 2, kernelSize: 4, temperature, rng: 0 });
  const cold = make(6, 0);
  for (let k = 0; k < 30; k++) assert.equal(cold.at(v(0.9, 0.5))[0], 0);
  assert.deepEqual([...make(5, 0).getProbs(v(0.5, 0.5))], [0.5, 0.5]);
  assert.deepEqual([...make(6, 1e-320).getProbs(v(0.4, 0.6))].sort(), [0, 1]);
});

test("typed arrays still work as rows and colors", () => {
  const gray = new ff.MatrixField({ ...box, data: GRAY.map((row) => Float32Array.from(row)) });
  assert.equal(gray.at(v(0, 0)), new ff.MatrixField({ ...box, data: GRAY }).at(v(0, 0)));
  const typed = COLOR.map((row) => row.map((c) => Float64Array.from(c)));
  const color = new ff.MatrixColorField({ ...box, data: typed, nColors: 2, rng: 0 });
  assert.equal(color.at(v(0.5, 0.5)).length, 3);
});

test("PerlinField needs a scale above 0", () => {
  for (const scale of [0, -1, NaN]) throws(() => new ff.PerlinField({ scale }), /scale above 0/);
});

test("MatrixColorField checks its color space, backend and stdScale", () => {
  const make = (options) => () => new ff.MatrixColorField({ ...box, data: COLOR, nColors: 2, ...options });
  throws(make({ colorSpace: "lab" }), /Unknown color_space: lab/);
  throws(make({ backend: "foo" }), /Unknown backend: foo/);
  for (const stdScale of [-1, NaN]) throws(make({ backend: "gmm", stdScale }), /std_scale must be 0 or more/);
  for (const bad of [-0.1, 256, NaN]) {
    const data = [[[bad, 0, 0], [1, 0, 0]]];
    for (const options of [{ colorSpace: "hsv" }, { backend: "gmm" }]) {
      throws(make({ data, ...options }), /from 0 to 1 or from 0 to 255/);
    }
  }
});

test("stdScale changes the draws at any time, and repeated colors give no NaN", () => {
  const f = new ff.MatrixColorField({ ...box, data: COLOR, nColors: 6, backend: "gmm", rng: 0 });
  const x = v(0.5, 0.5);
  f.stdScale = 0;
  const mean = JSON.stringify(f.at(x));
  assert.ok(f.palette.some((p) => JSON.stringify(p) === mean));
  f.stdScale = 1000;
  for (let i = 0; i < 100; i++) assert.ok(f.at(x).every((c) => c >= 0 && c <= 1));
  assert.notEqual(JSON.stringify(f.at(x)), mean);
  const flat = [[[0.5, 0.5, 0.5], [0.5, 0.5, 0.5]], [[0.5, 0.5, 0.5], [0.5, 0.5, 0.5]]];
  for (const colorSpace of ["rgb", "hsv"]) {
    const g = new ff.MatrixColorField({ ...box, data: flat, nColors: 3, backend: "gmm", colorSpace, rng: 0 });
    assert.ok(g.at(x).every((c) => Math.abs(c - 0.5) < 0.05));
  }
});
