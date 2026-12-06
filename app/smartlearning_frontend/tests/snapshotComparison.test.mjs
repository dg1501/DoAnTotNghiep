import assert from "node:assert/strict";
import test from "node:test";
import { compareSnapshots, snapshotScore, snapshotTime } from "../src/snapshotComparison.mjs";

const first = {
  id: 1, course_id: "A", scope: "chapter", chapter_id: "1", created_at: "2026-11-20T10:00:00Z",
  score_percent: 50, possible_points: 20, score_source: "fixture", score_basis_id: "set-a",
  model_name: "local_v3", total_questions: 3, attempted_questions: 2, snapshot_fingerprint: "before",
};
const second = { ...first, id: 2, created_at: "2026-11-21T10:00:00+00:00", score_percent: 68.23, snapshot_fingerprint: "after" };

test("snapshot deltas preserve precision, sign, zero and unchanged aggregate", () => {
  for (const [score_percent, delta] of [[68.23, 18.23], [45, -5], [0, -50], [50, 0]]) {
    assert.deepEqual(compareSnapshots(first, { ...second, score_percent }), { reason: "", delta });
  }
});

for (const [label, overrides] of [
  ["different course", { course_id: "B" }],
  ["different chapter", { chapter_id: "2" }],
  ["different scope", { scope: "course", chapter_id: null }],
  ["different provider", { model_name: "other" }],
  ["different score source", { score_source: "other" }],
  ["different sample basis", { score_basis_id: "set-b" }],
  ["different number of observations", { attempted_questions: 3 }],
  ["missing comparability metadata", { score_basis_id: undefined }],
  ["missing score", { score_percent: null }],
  ["invalid denominator", { possible_points: 0 }],
  ["invalid timestamp", { created_at: "not a date" }],
  ["impossible date", { created_at: "2026-02-30T00:00:00Z" }],
  ["same instant with offset", { created_at: "2026-11-20T17:00:00+07:00" }],
  ["reversed time", { created_at: "2026-11-19T10:00:00Z" }],
  ["same data fingerprint", { snapshot_fingerprint: "before" }],
  ["missing data fingerprint", { snapshot_fingerprint: undefined }],
]) {
  test(label, () => {
    const outcome = compareSnapshots(first, { ...second, ...overrides });
    assert.equal(outcome.delta, null);
    assert.ok(outcome.reason);
  });
}

test("empty and single snapshots refuse comparisons; a real zero can be plotted", () => {
  assert.equal(compareSnapshots(null, null).delta, null);
  assert.equal(compareSnapshots(first, null).delta, null);
  assert.equal(snapshotScore({ ...first, score_percent: 0 }), 0);
  assert.equal(snapshotScore({ ...first, score_percent: null }), null);
  assert.ok(Number.isNaN(snapshotTime({ created_at: "2026-11-20T10:00:00" })));
});

