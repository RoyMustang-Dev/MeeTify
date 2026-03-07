[PASS] Step 1: Environment variables validated with .env.test primary and .env fallback. | artifact=/Users/tabishjamal/Downloads/Project/MeeTify/meetify/artifacts/run-20260302-184456/env-validation.json
[PASS] Step 2: ModelsLab chat auth probe succeeded; models endpoint anomaly logged as note. | artifact=/Users/tabishjamal/Downloads/Project/MeeTify/meetify/artifacts/run-20260302-184456/modelslab-check.json
[PASS] Step 3: Backend started with debug logging and readiness token detected. | artifact=/Users/tabishjamal/Downloads/Project/MeeTify/meetify/artifacts/run-20260302-184456/backend-startup.json
[PASS] Step 4: Executable checks completed with cross-platform best-effort diagnostics. | artifact=/Users/tabishjamal/Downloads/Project/MeeTify/meetify/artifacts/run-20260302-184456/executable-checks.json
[FAIL] Step 5: UI automation failed: page.waitForFunction: Timeout 30000ms exceeded. | artifact=/Users/tabishjamal/Downloads/Project/MeeTify/meetify/artifacts/run-20260302-184456/ui-results.json
[FAIL] Step 6: Provider join checks did not produce results. | artifact=/Users/tabishjamal/Downloads/Project/MeeTify/meetify/artifacts/run-20260302-184456/provider-join-results.json
[PASS] Step 7: Audio capture/STT/diarization/timestamp verification complete. | artifact=/Users/tabishjamal/Downloads/Project/MeeTify/meetify/artifacts/run-20260302-184456/audio-test-results.json
[PASS] Step 8: Summary JSON generated and validated for required schema. | artifact=/Users/tabishjamal/Downloads/Project/MeeTify/meetify/artifacts/run-20260302-184456/summary-validation.json
[PASS] Step 9: PDF generated at /Users/tabishjamal/Downloads/Project/MeeTify/meetify/output/codex-summary-meetify.pdf. | artifact=/Users/tabishjamal/Downloads/Project/MeeTify/meetify/artifacts/run-20260302-184456/pdf-validation.json
[PASS] Step 10: Slack and email notifications succeeded (email provider: local_outbox). Discord intentionally skipped. | artifact=/Users/tabishjamal/Downloads/Project/MeeTify/meetify/artifacts/run-20260302-184456/webhook-responses.json
[SKIP] Step 10: Discord webhook skipped by policy (no configured webhook URL). | artifact=/Users/tabishjamal/Downloads/Project/MeeTify/meetify/artifacts/run-20260302-184456/email-responses.json
[PASS] Step 11: Executable diagnostics report generated for macOS/Windows/Linux. | artifact=/Users/tabishjamal/Downloads/Project/MeeTify/meetify/artifacts/run-20260302-184456/executable-diagnostics.md
[PASS] Step 12: Unsigned executable recommendations documented. | artifact=/Users/tabishjamal/Downloads/Project/MeeTify/meetify/artifacts/run-20260302-184456/signing-recommendations.md

Final Summary
PASS steps: 10
FAIL steps: 2
WARNINGS: 0
SKIP steps: 1
Artifacts directory: /Users/tabishjamal/Downloads/Project/MeeTify/meetify/artifacts/run-20260302-184456
Recommended fixes:
- Step 5/6: Ensure Vite + backend are reachable and Playwright browsers are installed.
- Step 5/6: Ensure Vite + backend are reachable and Playwright browsers are installed.
[PASS] Step 13: Artifacts collated and legacy logs overwritten after step 12. | artifact=/Users/tabishjamal/Downloads/Project/MeeTify/meetify/meetify-test-report2.txt
[WARNING] Step 14: Final summary generated. | artifact=/Users/tabishjamal/Downloads/Project/MeeTify/meetify/artifacts/run-20260302-184456/final-summary.log
