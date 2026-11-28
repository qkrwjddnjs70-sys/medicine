@echo off
rem 성분노트 후기 요약 하나씩 채우기: 30분마다 2개(하루 최대 약 50개, Workers AI 무료 한도를 사용자 몫으로 남김)
rem 예약작업 SeongbunReviewFill 매일 09:40~21:40 30분 간격(한도 리셋 09:00 이후), 후기 글 많은 제품부터 -> review_digest.json 만 커밋·푸시(자동 배포)
cd /d C:\Users\qkrwj\health-compare
set PYTHONUTF8=1
echo ===== %date% %time% >> review_fill.log
git pull --ff-only >> review_fill.log 2>&1
python build_reviews.py --missing --limit 2 >> review_fill.log 2>&1
if errorlevel 1 (
  echo [fail] build_reviews aborted - no commit >> review_fill.log
  exit /b 1
)
git add web\data\review_digest.json
git commit -m "chore: daily review digest fill (+2)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" -- web\data\review_digest.json >> review_fill.log 2>&1
git push origin main >> review_fill.log 2>&1
