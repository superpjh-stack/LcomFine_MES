-- C2 판 현장 전달 · 회수 (2026-12-16 · D-536). 데이터가 있는 DB 에 소유자 역할로 한 번 돌린다(다시 돌려도 같다).
begin;
alter table plate_usage add column if not exists handed_to   text;   -- 현장에서 받은 사람 (전달)
alter table plate_usage add column if not exists returned_on date;   -- 회수일 — 비어 있으면 현장에 나가 있다
alter table plate_usage add column if not exists returned_by text;   -- 회수를 기록한 login_id
alter table plate_usage add column if not exists return_note text;   -- 회수 비고 (판 상태 등)
do $$ begin
  if not exists (select 1 from pg_constraint where conname = 'plate_usage_return_chk') then
    alter table plate_usage add constraint plate_usage_return_chk check (returned_on is null or returned_on >= used_on);
  end if;
end $$;
commit;
