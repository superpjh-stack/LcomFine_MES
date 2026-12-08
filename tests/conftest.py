"""테스트는 예시 데이터가 든 **별도 DB `lcomfine_test`** 에서 돈다 — `lcomfine_db` 에는 실제 데이터가 있고 테스트가 시드·알림을 쓴다."""
import os

os.environ["LCOMFINE_PG_DSN"] = os.environ.get("LCOMFINE_TEST_PG_DSN") or "postgresql:///lcomfine_test"
