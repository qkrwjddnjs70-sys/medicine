# 성분노트 (프로토타입)

같은 성분 일반의약품 찾기 · 약/영양제 성분 중복 경고 · 약↔영양제 궁합 · 일반약 참고가 비교.

## 구조 (Cloudflare Worker + 정적 에셋)
```
web/                 정적 사이트 (Worker assets 폴더)
  index.html         화면
  engine.js          판정 엔진 (브라우저에서 실행)
  data/drugs.json    의약품 DB (build_db.py로 생성: 일반약 성분·함량·용법 + 전문약 목록)
  data/rules.json    판정·궁합 규칙 (export_rules.py로 생성)
  data/otc_prices.json  일반약 참고가
src/worker.js        Worker 진입점: /api/supp 처리, 나머지는 web/ 정적 파일
src/supp.js          식품안전나라 건기식 API 프록시 (인증키 숨김)
```

## Cloudflare 배포
1. Cloudflare 대시보드 → Workers & Pages → Create → **Import a repository** → 이 저장소 선택
2. Build command 비움, Deploy command는 기본값 `npx wrangler deploy` 그대로 (wrangler.toml이 설정을 담고 있음)
3. 배포 후 Settings → Variables and Secrets → **`FOODSAFETY_API_KEY`** (Secret) 추가
4. 이후 `main`에 푸시하면 자동 배포

## 로컬 실행
```
npx wrangler dev --port 8788     # .dev.vars 에 FOODSAFETY_API_KEY=... (git 제외)
```

## 데이터 갱신
```
python build_db.py        # 의약품안전나라 수집(재개 가능) → web/data/drugs.json
python export_rules.py    # engine.py·pairing.py 규칙 → web/data/rules.json
python build_popularity.py  # 브랜드 인기순(네이버 후기 글 수) → web/data/popularity.json (월 1회)
python build_prices.py      # 브랜드 참고가(발키리 약국 등록가 최저·최고·평균) → web/data/otc_prices.json (월 1회, 1초 간격). 잘못 잡히는 브랜드는 BLOCK에
python build_reviews.py     # 대표 브랜드 카드용 후기 요약(배포된 /api/reviews 호출) → web/data/review_digest.json (월 1회, 3초 간격, --missing=빈 것만)
python build_supp.py        # 건강기능식품 종류별 많이 찾는 제품(식품안전나라 I0030 + 네이버 후기 글 수) → web/data/supp_cats.json (월 1회, 40분 안팎, --meta=문구만). 끝나면 build_reviews.py --missing
node build_pages.mjs        # 검색엔진용 정적 페이지 + sitemap.xml (데이터 바꾸면 항상 마지막에)
```
- 정적 페이지: /drug/{품목코드} · /cat/{종류} · /ingr/{n} · /pair/{a}-{b} · /list/. 얇은 제품 페이지는 noindex.
  도메인을 바꾸면 `SITE_BASE=https://새도메인 node build_pages.mjs`로 다시 생성(index.html canonical도 수정).
- 의약품 데이터는 의약품안전나라 검색 결과 수집 — **프로토타입 전용**. 출시 전 공공데이터포털 '의약품 제품 허가정보' 공식 API로 교체할 것.
- `app.py`(파이썬 서버)는 초기 프로토타입용 로컬 서버로, 배포에는 쓰지 않음.

결과는 식약처 허가정보 기반 참고 정보이며 진단·처방이 아닙니다.
