-- @table product_plan | WO | 시안부터 지시 및 인계까지의 기획 이력
create table if not exists product_plan (
    id bigserial primary key,
    artwork_id bigint not null references artwork(id),
    request_id bigint references production_request(id),
    work_order_id bigint unique references work_order(id),
    stage text not null default 'basic' check (stage in ('basic','design','meeting','review','issue','final','plate','handover','ready','closed')),
    version integer not null default 1,
    details jsonb not null default '{}',
    history jsonb not null default '[]',
    updated_at timestamptz not null default now()
);
create index if not exists product_plan_art on product_plan(artwork_id,stage);
create index if not exists product_plan_request on product_plan(request_id);
alter table outsource_order add column if not exists work_order_id bigint references work_order(id);
do $$ begin
    if exists (select from pg_roles where rolname='lcomfine_app') then
        grant select,insert,update on product_plan to lcomfine_app;
        grant usage,select on sequence product_plan_id_seq to lcomfine_app;
    end if;
end $$;
