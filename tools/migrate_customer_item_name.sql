-- B2 고객사 발주명 (2026-12-16 · D-535). 데이터가 있는 DB 에 소유자 역할로 한 번 돌린다(다시 돌려도 같다).
--   psql "$LCOMFINE_PG_DSN" -f tools/migrate_customer_item_name.sql
begin;

-- @table customer_item_name | BAS | 고객사 발주명 — 같은 품목을 거래처마다 다른 이름으로 부른다
create table if not exists customer_item_name (
    id                 bigserial primary key,                        -- 내부 키
    customer_id        bigint not null references customer (id),     -- 거래처
    item_id            bigint not null references item (id),         -- 품목 (내부 제품명은 item.item_name 그대로)
    customer_item_name text not null,                                -- 거래처가 발주서 · 거래명세서에 쓰는 이름
    created_at         timestamptz not null default now(),           -- 등록 일시
    created_by         text,                                         -- 등록자 login_id
    updated_at         timestamptz,                                  -- 수정 일시
    updated_by         text,                                         -- 수정자 login_id
    constraint customer_item_name_uq unique (customer_id, item_id),
    constraint customer_item_name_chk check (btrim(customer_item_name) <> '')
);
create index if not exists customer_item_name_item_idx on customer_item_name (item_id);

do $$
begin
    if exists (select 1 from pg_roles where rolname = 'lcomfine_app') then
        grant select, insert, update, delete on customer_item_name to lcomfine_app;
        grant usage, select on sequence customer_item_name_id_seq to lcomfine_app;
    end if;
end
$$;

commit;
