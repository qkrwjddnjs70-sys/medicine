# 성분노트 (프로토타입)

같은 성분 일반의약품 찾기 · 약/영양제 성분 중복 경고 · 약↔영양제 궁합 · 일반약 참고가 비교.

## 실행
```
python app.py   # http://127.0.0.1:8790
```
- 의약품: 의약품안전나라(nedrug.mfds.go.kr) 검색 스크래핑 — **프로토타입 전용**, 출시 전 공공데이터포털 공식 API로 교체 필요
- 건강기능식품: 식품안전나라 OpenAPI I0030. 환경변수 `FOODSAFETY_API_KEY` (없으면 sample 키, 5건 제한)
- 가격: `data/otc_prices.json` (약국 영수증 인증 참고가, 수동 갱신)

## 파일
- `app.py` 서버 / `engine.py` 동일성분·중복 판정 / `nedrug.py` 의약품 수집 / `supp.py` 건기식 라벨 파서 / `pairing.py` 약-영양제 궁합 규칙 / `web/index.html` 화면

결과는 식약처 허가정보 기반 참고 정보이며 진단·처방이 아닙니다.
