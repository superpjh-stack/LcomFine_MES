-- G2 거래처별 복수 납품처 · 출하 배송 정보 (2026-12-16 · D-537). 데이터가 있는 DB 에 소유자 역할로 한 번 돌린다(다시 돌려도 같다).
begin;

-- @table customer_ship_to | BAS | 납품처 — 한 거래처의 여러 배송지
create table if not exists customer_ship_to (
    id            bigserial primary key,                             -- 내부 키
    customer_id   bigint not null references customer (id),          -- 거래처
    ship_to_name  text not null,                                     -- 납품처 이름 (거래처 안에서 중복 금지)
    address       text,                                              -- 주소 · 연락처 (글자 그대로)
    use_yn        text not null default 'Y',                         -- 사용 여부 Y | N — N 이면 출하 지시에서 고를 수 없다
    created_at    timestamptz not null default now(),                -- 등록 일시
    created_by    text,                                              -- 등록자 login_id
    updated_at    timestamptz,                                       -- 수정 일시
    updated_by    text,                                              -- 수정자 login_id
    constraint customer_ship_to_uq unique (customer_id, ship_to_name),
    constraint customer_ship_to_name_chk check (btrim(ship_to_name) <> ''),
    constraint customer_ship_to_use_chk check (use_yn in ('Y', 'N'))
);

alter table shipment_order add column if not exists ship_to_id      bigint references customer_ship_to (id);  -- 납품처 (없으면 거래처 주소)
alter table shipment_order add column if not exists delivery_method text;           -- 배송 방법 (택배 · 퀵서비스 등 — 글자 그대로)
alter table shipment_order add column if not exists delivery_ref    text;           -- 송장 번호 · 배송 참조
alter table shipment_order add column if not exists delivery_fee    numeric(16,2);  -- 운임 (원) — 물류 월마감 대조용
do $$ begin
  if not exists (select 1 from pg_constraint where conname = 'shipment_order_fee_chk') then
    alter table shipment_order add constraint shipment_order_fee_chk check (delivery_fee is null or delivery_fee >= 0);
  end if;
end $$;
create index if not exists shipment_order_ship_to_idx on shipment_order (ship_to_id);

do $$
begin
    if exists (select 1 from pg_roles where rolname = 'lcomfine_app') then
        grant select, insert, update, delete on customer_ship_to to lcomfine_app;
        grant usage, select on sequence customer_ship_to_id_seq to lcomfine_app;
    end if;
end
$$;

commit;
