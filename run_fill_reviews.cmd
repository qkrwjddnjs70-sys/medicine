@echo off
rem 성분노트 후기 요약 채우기: 새벽 2~6시, 20분마다 4개(하루 최대 약 48개, Workers AI 무료 한도 사용)
rem 예약작업 SeongbunReviewFill 매일 02:00부터 4시간 동안 20분 간격(사용자가 PC를 안 쓰는 시간, 놓친 실행은 건너뜀) -> review_digest.json 만 커밋·푸시(자동 배포)
cd /d C:\Users\qkrwj\health-compare
set PYTHONUTF8=1
echo ===== %date% %time% >> review_fill.log
git pull --ff-only >> review_fill.log 2>&1
python build_reviews.py --missing --limit 4 >> review_fill.log 2>&1
if errorlevel 1 (
  echo [fail] build_reviews aborted - no commit >> review_fill.log
  exit /b 1
)
git add web\data\review_digest.json
git commit -m "chore: daily review digest fill (+4)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" -- web\data\review_digest.json >> review_fill.log 2>&1
git push origin main >> review_fill.log 2>&1
