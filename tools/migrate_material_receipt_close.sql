begin;

-- @table material_receipt_close | MAT | 자재 입고 월마감
create table if not exists material_receipt_close (
    month_start date primary key,                                    -- 마감 대상 월의 첫날
    closed_at   timestamptz not null default clock_timestamp(),       -- 마감 일시
    closed_by   text not null,                                       -- 마감자 로그인 ID
    constraint material_receipt_close_month_chk check (extract(day from month_start) = 1)
);

-- @table material_receipt_correction | MAT | 마감 후 자재 입고 변경 이력
create table if not exists material_receipt_correction (
    id             bigserial primary key,                            -- 내부 키
    receipt_id     bigint not null references material_receipt (id), -- 정정 입고
    changed_at     timestamptz not null default clock_timestamp(),    -- 변경 일시
    changed_by     text not null,                                    -- 변경자 로그인 ID
    reason         text not null,                                    -- 변경 사유
    changes        jsonb not null,                                   -- 변경 항목별 이전값·이후값
    before_amount  numeric,                                          -- 변경 전 단가 입력 LOT 금액 합계 (원)
    after_amount   numeric,                                          -- 변경 후 단가 입력 LOT 금액 합계 (원)
    before_unpriced integer not null,                                -- 변경 전 단가 미입력 LOT 수
    after_unpriced integer not null,                                 -- 변경 후 단가 미입력 LOT 수
    constraint material_receipt_correction_reason_chk check (btrim(reason) <> '')
);
create index if not exists material_receipt_correction_receipt_idx on material_receipt_correction (receipt_id, id desc);

-- 기본 앱 역할. 사용자 지정 앱 역할에는 배포 시 roles.apply를 실행한다.
do $$
begin
    if exists (select 1 from pg_roles where rolname = 'lcomfine_app') then
        revoke update, delete, truncate on material_receipt_close, material_receipt_correction from lcomfine_app;
        grant select, insert on material_receipt_close, material_receipt_correction to lcomfine_app;
        grant usage, select on sequence material_receipt_correction_id_seq to lcomfine_app;
    end if;
end
$$;

commit;
