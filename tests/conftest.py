"""테스트는 예시 데이터가 든 **별도 DB `lcomfine_test`** 에서 돈다 — `lcomfine_db` 에는 실제 데이터가 있고 테스트가 시드·알림을 쓴다."""
import os

from psycopg.conninfo import conninfo_to_dict

from lcomfine.app.settings import load_dotenv

load_dotenv()
test_dsn = os.environ.get("LCOMFINE_TEST_PG_DSN") or "postgresql:///lcomfine_test"
if conninfo_to_dict(test_dsn).get("dbname") == "lcomfine_db":
    raise RuntimeError("업무 DB에서는 테스트를 실행할 수 없습니다.")
os.environ["LCOMFINE_PG_DSN"] = test_dsn
os.environ.setdefault("LCOMFINE_TEST_PG_DSN", test_dsn)
