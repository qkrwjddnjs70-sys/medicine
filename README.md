# 성분노트 (프로토타입)

같은 성분 일반의약품 찾기 · 약/영양제 성분 중복 경고 · 약↔영양제 궁합 · 일반약 참고가 비교.

## 구조 (Cloudflare Pages)
```
web/                 정적 사이트 (Pages 출력 폴더)
  index.html         화면
  engine.js          판정 엔진 (브라우저에서 실행)
  data/drugs.json    의약품 DB (build_db.py로 생성: 일반약 성분·함량·용법 + 전문약 목록)
  data/rules.json    판정·궁합 규칙 (export_rules.py로 생성)
  data/otc_prices.json  일반약 참고가
functions/api/supp.js   /api/supp — 식품안전나라 건기식 API 프록시 (인증키 숨김)
```

## Cloudflare 배포
1. Cloudflare 대시보드 → Workers & Pages → Create → Pages → **Connect to Git** → 이 저장소 선택
2. Build settings: Framework 없음, Build command 비움, **Build output directory: `web`**
3. Settings → Variables and Secrets → **`FOODSAFETY_API_KEY`** (Secret) 추가 → 재배포
4. 이후 `main`에 푸시하면 자동 배포

## 로컬 실행
```
npx wrangler pages dev web --port 8788     # .dev.vars 에 FOODSAFETY_API_KEY=... (git 제외)
```

## 데이터 갱신
```
python build_db.py        # 의약품안전나라 수집(재개 가능) → web/data/drugs.json
python export_rules.py    # engine.py·pairing.py 규칙 → web/data/rules.json
```
- 의약품 데이터는 의약품안전나라 검색 결과 수집 — **프로토타입 전용**. 출시 전 공공데이터포털 '의약품 제품 허가정보' 공식 API로 교체할 것.
- `app.py`(파이썬 서버)는 초기 프로토타입용 로컬 서버로, 배포에는 쓰지 않음.

결과는 식약처 허가정보 기반 참고 정보이며 진단·처방이 아닙니다.
