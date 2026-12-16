-- F1 최종검수 수량 · 불량유형 (2026-12-16 · D-538). 데이터가 있는 DB 에 소유자 역할로 한 번 돌린다(다시 돌려도 같다).
begin;
alter table product_inspection add column if not exists inspected_qty numeric(14,3);                -- 최종검수 수량 (선택)
alter table product_inspection add column if not exists defect_qty    numeric(14,3);                -- 불량 수량 — 유형별 합 (선택)
alter table product_inspection add column if not exists defects       jsonb not null default '{}'::jsonb;  -- 불량유형 코드 → 수량 (공통코드 불량유형)
do $$ begin
  if not exists (select 1 from pg_constraint where conname = 'product_inspection_qty_chk') then
    alter table product_inspection add constraint product_inspection_qty_chk
      check ((inspected_qty is null or inspected_qty >= 0) and (defect_qty is null or defect_qty >= 0)
             and (inspected_qty is null or defect_qty is null or defect_qty <= inspected_qty));
  end if;
end $$;
commit;
