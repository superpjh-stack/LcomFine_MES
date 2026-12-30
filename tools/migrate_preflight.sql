create table if not exists work_preflight (
    work_order_id bigint not null references work_order(id) on delete cascade,
    revision integer not null check (revision > 0),
    area text not null check (area in ('design','plate','ppm','start')),
    payload jsonb not null,
    author text not null,
    recorded_at timestamptz not null default now(),
    primary key(work_order_id, revision)
);
do $$ begin
    if exists (select from pg_roles where rolname='lcomfine_app') then
        grant select,insert on work_preflight to lcomfine_app;
    end if;
end $$;
-- @table outsource_order | STD | 디자인 외주 발주와 입고
create table if not exists outsource_order (
    id bigserial primary key,
    item_id bigint not null references item(id),
    ordered_on date not null,
    vendor text not null,
    category text not null,
    vendor_code text not null,
    memo text,
    ordered_by text not null,
    received_on date check (received_on >= ordered_on),
    received_by text
);
create index if not exists outsource_date on outsource_order(ordered_on);
do $$ begin
    if exists (select from pg_roles where rolname='lcomfine_app') then
        grant select,insert,update on outsource_order to lcomfine_app;
        grant usage,select on sequence outsource_order_id_seq to lcomfine_app;
    end if;
end $$;
