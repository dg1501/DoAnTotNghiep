"""SmartLearning ORA: Gemini sinh mau -> train CPU -> danh gia bai tu luan.
Cai: pip install scikit-learn joblib
Lenh: python train_ora_fast.py generate --limit 10
      python train_ora_fast.py train
      python train_ora_fast.py predict --question-id "..." --answer "..."
"""
import argparse
import json
import os
import random
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
ESSAYS = DATA / 'essays.jsonl'
SAMPLES = DATA / 'ora_training_samples.jsonl'
MODEL = DATA / 'ora_cpu_model.joblib'
MODEL_NAME = os.getenv('GEMINI_MODEL', 'gemini-2.5-flash')


def read_jsonl(path):
    if not path.exists():
        raise FileNotFoundError(f'Khong tim thay: {path}')
    with path.open(encoding='utf-8-sig') as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def questions():
    return {q['question_id']: q for q in read_jsonl(ESSAYS)
            if q.get('type') == 'openassessment'}


def criteria(q):
    return q.get('rubric_criteria') or q.get('rubric') or []


def prompt_text(q):
    p = q.get('prompts') or q.get('prompt') or []
    if isinstance(p, list):
        return '\n'.join(x.get('description', str(x)) if isinstance(x, dict) else str(x) for x in p)
    return str(p)


def levels(c):
    opts = sorted(c.get('options', []), key=lambda x: int(x.get('points', 0)))
    return [(str(x.get('name', '')), int(x['points']), str(x.get('explanation', ''))) for x in opts]


def ask_gemini(q):
    key = os.getenv('GEMINI_API_KEY', '').strip()
    if not key:
        raise RuntimeError('Thieu GEMINI_API_KEY trong PowerShell.')
    rubric = criteria(q)
    rubric_spec = [{'name': c['name'], 'label': c.get('label', ''),
                    'allowed_points': [p for _, p, _ in levels(c)]} for c in rubric]
    instruction = (
        'Ban dang tao DU LIEU GIA LAP cho huan luyen, khong cham sinh vien that. '
        'Tra ve DUY NHAT JSON object voi key "samples" la array 4 object. '
        'Moi object co "answer" (bai tu luan tieng Viet 100-450 tu), '
        '"scores" (object ten tieu chi -> diem so nguyen), "feedback" (nhan xet tieng Viet). '
        'Bon bai phai khac nhau: 1 dung tot, 1 dung mot phan, 1 sai nhieu, 1 hon hop. '
        'Noi dung phai sat de bai, kien thuc dung, khong lap lai may moc. '
        'CHI dung diem duoc phep theo rubric. Khong co markdown.\n'
        f'DE BAI:\n{prompt_text(q)}\nRUBRIC:\n{json.dumps(rubric_spec, ensure_ascii=False)}'
    )
    url = ('https://generativelanguage.googleapis.com/v1beta/models/'
           + MODEL_NAME + ':generateContent')
    payload = {'contents': [{'parts': [{'text': instruction}]}],
               'generationConfig': {'responseMimeType': 'application/json', 'temperature': 0.8}}
    req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'),
                                 headers={'Content-Type': 'application/json', 'x-goog-api-key': key},
                                 method='POST')
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = json.load(resp)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f'Gemini HTTP {exc.code}: {exc.read().decode("utf-8", "replace")[:700]}') from exc
    try:
        txt = ''.join(p.get('text', '') for p in raw['candidates'][0]['content']['parts'])
        return json.loads(txt)['samples']
    except (KeyError, IndexError, json.JSONDecodeError) as exc:
        raise RuntimeError(f'Gemini khong tra JSON dung: {str(raw)[:500]}') from exc


def generate(limit):
    DATA.mkdir(exist_ok=True)
    qs = questions()
    done = {x['question_id'] for x in read_jsonl(SAMPLES)} if SAMPLES.exists() else set()
    covered = {}
    for qid in done:
        if qid in qs:
            cid = qs[qid].get('course_id')
            covered[cid] = covered.get(cid, 0) + 1
    pending = {}
    ranked = []
    for qid, q in qs.items():
        if qid not in done:
            cid = q.get('course_id')
            ranked.append((covered.get(cid, 0) + pending.get(cid, 0), cid, q))
            pending[cid] = pending.get(cid, 0) + 1
    ranked.sort(key=lambda item: (item[0], item[1]))
    selected = [q for _, _, q in ranked[:limit]]
    if not selected:
        print('Khong con de moi trong gioi han.'); return
    for idx, q in enumerate(selected, 1):
        try:
            samples = ask_gemini(q)
            valid = []
            for s in samples:
                if not isinstance(s.get('answer'), str) or len(s['answer'].strip()) < 30:
                    continue
                scores = s.get('scores', {})
                if not all(isinstance(scores.get(c['name']), int) and
                           scores[c['name']] in [p for _, p, _ in levels(c)]
                           for c in criteria(q)):
                    continue
                valid.append({'question_id': q['question_id'], 'course_id': q['course_id'],
                              'answer': s['answer'], 'scores': scores,
                              'feedback': s.get('feedback', ''),
                              'source': 'gemini_synthetic', 'review_status': 'unreviewed'})
            if not valid:
                print(f'[{idx}] BO QUA (nhan khong hop le): {q["question_id"]}'); continue
            with SAMPLES.open('a', encoding='utf-8') as f:
                for row in valid:
                    f.write(json.dumps(row, ensure_ascii=False) + '\n')
            print(f'[{idx}/{len(selected)}] {len(valid)} mau - {q.get("course_name", "")}', flush=True)
        except Exception as exc:
            print(f'[{idx}] LOI: {exc}', flush=True)
        time.sleep(1)
    print('Da luu:', SAMPLES)


def make_text(q, c, answer):
    return ('KHOA HOC ' + str(q.get('course_name', '')) + '\nDE BAI ' + prompt_text(q)[:1800]
            + '\nTIEU CHI ' + str(c.get('label', c['name'])) + ': ' + str(c.get('prompt', ''))
            + '\nBAI LAM ' + answer[:6000])


def train():
    try:
        import joblib
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import Pipeline
        from sklearn.model_selection import GroupShuffleSplit
        from sklearn.metrics import accuracy_score, mean_absolute_error
    except ImportError as exc:
        raise RuntimeError('Cai thu vien: pip install scikit-learn joblib') from exc
    qs = questions()
    X, y, groups = [], [], []
    for row in read_jsonl(SAMPLES):
        q = qs.get(row.get('question_id'))
        if not q: continue
        for c in criteria(q):
            name = c['name']
            pts = row.get('scores', {}).get(name)
            allowed = [p for _, p, _ in levels(c)]
            if pts not in allowed: continue
            X.append(make_text(q, c, row['answer']))
            y.append(allowed.index(pts))  # 0=thap, 1=trung, 2=cao
            groups.append(row['question_id'])
    if len(X) < 40 or len(set(groups)) < 3 or len(set(y)) < 2:
        raise RuntimeError('Can it nhat 40 nhan tieu chi, 3 de ORA va 2 muc diem. Hay generate them.')
    splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
    tr, te = next(splitter.split(X, y, groups))
    def build():
        return Pipeline([('tfidf', TfidfVectorizer(ngram_range=(1, 2), max_features=35000,
                                                 sublinear_tf=True, min_df=1)),
                         ('classifier', LogisticRegression(max_iter=1200, class_weight='balanced'))])
    model = build()
    model.fit([X[i] for i in tr], [y[i] for i in tr])
    preds = model.predict([X[i] for i in te])
    print(f'So nhan tieu chi: {len(X)} | So de: {len(set(groups))}')
    print(f'Kiem thu tren de CHUA xuat hien trong train: {len(te)} nhan')
    print(f'Accuracy muc rubric: {accuracy_score([y[i] for i in te], preds):.3f}')
    print(f'MAE muc rubric: {mean_absolute_error([y[i] for i in te], preds):.3f}')
    final_model = build()
    final_model.fit(X, y)
    joblib.dump({'model': final_model, 'question_count': len(set(groups))}, MODEL)
    print('Da luu model:', MODEL)
    print('CANH BAO: Du lieu Gemini gia lap chua duoc giao vien duyet; chi dung DEMO, khong lam diem chinh thuc.')


def predict(qid, answer):
    import joblib
    qs = questions()
    if qid not in qs:
        raise RuntimeError('question_id khong thuoc danh sach ORA trong essays.jsonl')
    if not MODEL.exists():
        raise RuntimeError('Chua co model. Hay chay train truoc.')
    q = qs[qid]
    model = joblib.load(MODEL)['model']  # Chi mo file model do chinh ban tao, khong tai tu nguon la.
    details = []
    for c in criteria(q):
        opts = levels(c)
        idx = int(model.predict([make_text(q, c, answer)])[0])
        idx = max(0, min(idx, len(opts) - 1))
        name, pts, explanation = opts[idx]
        suggestion = ('On tap va bo sung: ' + str(c.get('prompt', c.get('label', '')))
                      if idx < len(opts) - 1 else 'Tiep tuc duy tri tieu chi nay.')
        details.append({'criterion': c.get('label', c['name']), 'points': pts,
                        'max_points': max(x[1] for x in opts), 'level': name,
                        'rubric_explanation': explanation, 'suggestion': suggestion})
    result = {'question_id': qid, 'course_name': q.get('course_name'),
              'total': sum(x['points'] for x in details),
              'max_total': sum(x['max_points'] for x in details),
              'criteria': details, 'status': 'demo_not_official_grade'}
    print(json.dumps(result, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['inspect', 'generate', 'train', 'predict'])
    parser.add_argument('--limit', type=int, default=10)
    parser.add_argument('--question-id')
    parser.add_argument('--answer')
    args = parser.parse_args()
    if args.command == 'inspect':
        qs = questions()
        print('So de ORA:', len(qs))
        print('So khoa hoc:', len({q['course_id'] for q in qs.values()}))
        print('So mau:', sum(1 for _ in read_jsonl(SAMPLES)) if SAMPLES.exists() else 0)
        print('ID de dau:', next(iter(qs), 'Khong co'))
    elif args.command == 'generate': generate(args.limit)
    elif args.command == 'train': train()
    else:
        if not args.question_id or not args.answer:
            parser.error('predict can --question-id va --answer')
        predict(args.question_id, args.answer)


if __name__ == '__main__':
    try: main()
    except Exception as exc:
        print('LOI:', exc)
        raise SystemExit(1)
