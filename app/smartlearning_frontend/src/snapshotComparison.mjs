export function snapshotTime(row) {
  if (typeof row?.created_at !== "string" ||
      !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/i.test(row.created_at)) return NaN;
  const normalizedDay = Date.parse(row.created_at.slice(0, 10) + "T00:00:00Z");
  if (!Number.isFinite(normalizedDay) || new Date(normalizedDay).toISOString().slice(0, 10) !== row.created_at.slice(0, 10)) return NaN;
  return Date.parse(row.created_at);
}

export function snapshotScore(row) {
  return Number.isFinite(row?.score_percent) && row.score_percent >= 0 && row.score_percent <= 100 &&
    Number.isFinite(row.possible_points) && row.possible_points > 0 ? row.score_percent : null;
}

// Call only with records returned by the authenticated history API.
export function compareSnapshots(first, second) {
  const refuse = reason => ({ reason, delta: null });
  if (!first || !second) return refuse("Cần ít nhất hai bản đánh giá.");
  if (first.id === second.id) return refuse("Hãy chọn hai bản ghi khác nhau.");
  if (first.course_id !== second.course_id) return refuse("Hai bản ghi thuộc hai khóa khác nhau.");
  if (first.scope !== second.scope || (first.chapter_id ?? null) !== (second.chapter_id ?? null)) {
    return refuse("Hai bản ghi khác phạm vi hoặc khác chương.");
  }
  if (!first.course_id || !["course", "chapter"].includes(first.scope) ||
      (first.scope === "chapter" && !first.chapter_id)) return refuse("Thiếu thông tin phạm vi.");
  const olderTime = snapshotTime(first);
  const newerTime = snapshotTime(second);
  if (!Number.isFinite(olderTime) || !Number.isFinite(newerTime) || olderTime >= newerTime) {
    return refuse("Cần hai thời điểm hợp lệ và chọn bản cũ trước bản mới.");
  }
  const before = snapshotScore(first);
  const after = snapshotScore(second);
  if (before === null || after === null) return refuse("Thiếu tỷ lệ điểm hoặc mẫu số hợp lệ.");
  if (!first.score_source || !second.score_source || !first.score_basis_id || !second.score_basis_id ||
      !first.model_name || !second.model_name ||
      [first.model_name, second.model_name].some(name => name === "unknown")) {
    return refuse("Thiếu metadata xác minh nguồn điểm, tập bài hoặc cách tính tương đương.");
  }
  if (first.score_source !== second.score_source || first.score_basis_id !== second.score_basis_id ||
      first.model_name !== second.model_name || first.possible_points !== second.possible_points ||
      first.total_questions !== second.total_questions || first.attempted_questions !== second.attempted_questions) {
    return refuse("Nguồn điểm, cách tính hoặc tập quan sát khác nhau.");
  }
  if (!first.snapshot_fingerprint || !second.snapshot_fingerprint) {
    return refuse("Thiếu dấu vết để xác định hai snapshot có dữ liệu độc lập.");
  }
  if (first.snapshot_fingerprint === second.snapshot_fingerprint) {
    return refuse("Hai snapshot có cùng dữ liệu, không diễn giải như hai lần kiểm tra độc lập.");
  }
  return { reason: "", delta: Math.round((after - before) * 100) / 100 };
}

