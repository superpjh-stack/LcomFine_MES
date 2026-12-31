-- @table press_event | PRD | 인쇄기 관측값과 작업조건 이력
create table if not exists press_event (
    id bigserial primary key,
    equipment_code text not null,
    work_order_id bigint references work_order(id),
    observed_at timestamptz not null,
    received_at timestamptz not null default now(),
    source text not null check(source in ('maker','encoder','sensor','qc','manual')),
    event_key text not null,
    readings jsonb not null,
    created_by text not null,
    unique(equipment_code,source,event_key)
);
create index if not exists press_machine_time on press_event(equipment_code, observed_at desc,id desc);
create index if not exists press_order_time on press_event(work_order_id,equipment_code,observed_at desc,id desc);
do $$ begin
 if exists (select from pg_roles where rolname='lcomfine_app') then
    grant select,insert on press_event to lcomfine_app;
    grant usage,select on sequence press_event_id_seq to lcomfine_app;
 end if;
end $$;
