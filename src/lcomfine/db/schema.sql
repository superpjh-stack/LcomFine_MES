-- 엘컴화인 MES v2 — DB 스키마 (PostgreSQL 17 · DB lcomfine_db)
--
-- 이 파일이 테이블·컬럼의 **원본**이다. `contracts/db-schema.md` §4 는 이 파일과 실제 DB 의 렌더본이다(`make contracts`).
-- 고치는 사람은 아키텍트뿐이다. 개발자는 `progress-devN.md` §3 에 요청을 남긴다.
-- 테이블 이름 집합은 contracts/db-schema.md §1을 따른다.
--
-- 작성 규칙 — `tools/gen_contracts.py` 가 이 형식을 읽는다:
--   · 테이블 앞 한 줄:  `-- @` 다음에 `table <이름> | <영역> | <설명>`   영역 = 대메뉴 코드(nav.py) 또는 SYS
--   · 뷰 앞 한 줄:      `-- @` 다음에 `view <이름> | <설명>`
--   · 컬럼 한 줄에 하나, 줄 끝에 `-- 설명`. 제약 줄은 constraint 로 시작하고 한 줄에 하나.
--   · 공통 컬럼: id bigserial pk · created_at · created_by · updated_at · updated_by (맨 끝).
--     불변 행(조정 · 반품·정정)과 로그 테이블은 updated_* 를 두지 않는다. 자연키가 분명한 곳은 그 키가 pk 다.
--     sys_permission · sys_number_rule · sys_number_seq 에는 created_at 이 없다(설정 · 카운터 행 — updated_at 만, 카운터는 그것도 없음).
--     로그는 sys_access_log.logged_at · sys_change_log.changed_at 이 created_at 의 자리다.
--   · 코드 text · 수량 numeric(14,3) · 금액 numeric(16,2) · 날짜 date · 시각 timestamptz · 상태는 한글 check.
--   · 데이터가 있는 DB 에 컬럼을 더할 때는 ALTER 로 반영하고 여기서도 그 테이블의 맨 끝에 적는다.
--
-- 영역 → 테이블 (스펙 §4.1)
--   BAS  기준정보    item · customer · warehouse · location · customer_item_name · customer_ship_to
--   STD  인쇄 기준   spec_sheet · standard · plate · plate_usage · artwork · sample_sheet · exception_item
--   WO   작업지시    production_request · work_order · work_sequence
--   MAT  자재·입고   material_receipt · material_lot · material_issue · material_issue_line · product_receipt · product_lot
--                    material_receipt_close · material_receipt_correction
--   PRD  생산일보    production_daily
--   INS  검사일보    inspection_daily
--   QC   품질 검사   incoming_inspection · product_inspection
--   INV  재고        lot_stock · stock_move · stock_adjust
--   SHP  출하        shipment_order · shipment_line · shipment_adjust
--   COL  수금리포트  erp_upload_batch · erp_upload_row · erp_customer_map · erp_column_map
--   RPT  대시보드    (테이블 없음 — 화면을 열 때 집계 · D-505 · 데이터 질의는 D-529 로 없앴다)
--   MGT  경영관리    management_metric · management_target · management_target_version · management_threshold
--                    management_issue · management_action · financial_import_batch · financial_fact
--   DOC  문서관리    doc_account_map · sso_token
--   HOME 내 업무     notification · notification_setting
--   SYS  시스템      sys_role · sys_user · sys_permission · sys_common_code · sys_access_log · sys_change_log
--                    sys_number_rule · sys_number_seq
--
-- 추적 척추 (완료 기준 — 스펙 §4.2):
--   material_lot ─(material_issue_line.material_lot_id · work_order_id)→ work_order
--   work_order   ─(product_receipt.work_order_id · product_lot_id)→ product_lot
--   product_lot  ─(shipment_line.product_lot_id · shipment_order_id)→ shipment_order
--   분할 LOT = product_lot.parent_lot_id(material_lot.parent_lot_id) + stock_move(분할) 행

-- ════════════════════════════════════════════════════════════════════
-- SYS 시스템 — 역할 · 사용자 (업무 테이블이 참조하므로 먼저 만든다)
-- ════════════════════════════════════════════════════════════════════

-- @table sys_role | SYS | 역할(부서) — 정본 8부서. 역할을 늘리려면 행을 넣는다
create table sys_role (
    role_code   text primary key,                                    -- 부서 코드 (SL · PR · SH · DS · AC · ST · EX · ADM)
    role_name   text not null,                                       -- 부서 이름 (영업부 · 생산부 · …)
    sort_no     integer not null default 0,                          -- 표시 순서 (권한 표의 열 순서)
    use_yn      text not null default 'Y',                           -- 사용 여부 Y | N
    created_at  timestamptz not null default now(),                  -- 등록 일시
    created_by  text,                                                -- 등록자 login_id
    updated_at  timestamptz,                                         -- 수정 일시
    updated_by  text,                                                -- 수정자 login_id
    constraint sys_role_name_uq unique (role_name),
    constraint sys_role_use_chk check (use_yn in ('Y', 'N'))
);

-- @table sys_user | SYS | 사용자 계정 — 퇴사자는 지우지 않고 중지로 둔다(SYS-010)
create table sys_user (
    user_id           bigint generated always as identity primary key, -- 내부 키
    login_id          text not null,                                 -- 로그인 ID (사번)
    user_name         text not null,                                 -- 이름
    password_hash     text not null,                                 -- 비밀번호 해시 (PBKDF2 · 화면에 내보내지 않는다)
    role_code         text not null references sys_role (role_code), -- 부서(역할) — 요청마다 DB 에서 읽는다
    status            text not null default '정상',                  -- 정상 | 잠금 | 중지. 정상만 로그인한다
    fail_count        integer not null default 0,                    -- 연속 로그인 실패 횟수
    last_login_at     timestamptz,                                   -- 마지막 로그인
    session_epoch     integer not null default 0,                    -- 세션 판 번호 — 상태·비밀번호가 바뀌면 트리거가 +1. 로그인 때의 값과 다른 세션은 무효
    permission_overrides jsonb not null default '{}'::jsonb,
    revoked_sessions  jsonb not null default '{}'::jsonb,            -- 로그아웃한 세션 ID → 로그아웃 시각(epoch 초)
    created_at        timestamptz not null default now(),            -- 등록 일시
    created_by        text,                                          -- 등록자 login_id
    updated_at        timestamptz,                                   -- 수정 일시
    updated_by        text,                                          -- 수정자 login_id
    constraint sys_user_login_uq unique (login_id),
    constraint sys_user_status_chk check (status in ('정상', '잠금', '중지'))
);

-- ════════════════════════════════════════════════════════════════════
-- BAS 기준정보 — 품목 · 거래처 · 창고 · 위치
-- ════════════════════════════════════════════════════════════════════

-- @table item | BAS | 품목 — 제품과 원자재를 한 테이블에 구분으로. 품목 코드는 바꾸지 않는다
create table item (
    id          bigserial primary key,                               -- 내부 키
    item_code   text not null,                                       -- 품목 코드 (중복 금지 · 수정 불가)
    item_name   text not null,                                       -- 품목명
    item_type   text not null,                                       -- 구분: 제품 | 원자재 | 부자재 | 소모품 | 외주가공
    spec        text,                                                -- 규격 (글자 그대로 — 값은 받은 적 없다)
    unit        text,                                                -- 단위
    note        text,                                                -- 비고
    use_yn      text not null default 'Y',                           -- 사용 여부 Y | N — N 이면 의뢰·입고·출하 지시에서 고를 수 없다
    created_at  timestamptz not null default now(),                  -- 등록 일시
    created_by  text,                                                -- 등록자 login_id
    updated_at  timestamptz,                                         -- 수정 일시
    updated_by  text,                                                -- 수정자 login_id
    constraint item_code_uq unique (item_code),
    inspection_required boolean not null default true, -- 입고검사 대상
    constraint item_type_chk check (item_type in ('제품','원자재','부자재','소모품','외주가공')),
    constraint item_use_chk check (use_yn in ('Y', 'N'))
);

-- @table customer | BAS | 거래처 — 의뢰·출하의 상대. ERP 거래처와는 erp_customer_map 으로 잇는다
create table customer (
    id             bigserial primary key,                            -- 내부 키
    customer_code  text not null,                                    -- 거래처 코드 (중복 금지 · 수정 불가)
    customer_name  text not null,                                    -- 거래처명
    contact_name   text,                                             -- 담당자
    phone          text,                                             -- 연락처
    address        text,                                             -- 주소
    note           text,                                             -- 비고
    use_yn         text not null default 'Y',                        -- 사용 여부 Y | N
    created_at     timestamptz not null default now(),               -- 등록 일시
    created_by     text,                                             -- 등록자 login_id
    updated_at     timestamptz,                                      -- 수정 일시
    updated_by     text,                                             -- 수정자 login_id
    constraint customer_code_uq unique (customer_code),
    constraint customer_use_chk check (use_yn in ('Y', 'N'))
);

-- @table customer_item_name | BAS | 고객사 발주명 — 같은 품목을 거래처마다 다른 이름으로 부른다
create table customer_item_name (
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
create index customer_item_name_item_idx on customer_item_name (item_id);

-- @table customer_ship_to | BAS | 납품처 — 한 거래처의 여러 배송지
create table customer_ship_to (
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

-- @table warehouse | BAS | 창고
create table warehouse (
    id              bigserial primary key,                           -- 내부 키
    warehouse_code  text not null,                                   -- 창고 코드 (중복 금지 · 수정 불가)
    warehouse_name  text not null,                                   -- 창고명
    note            text,                                            -- 비고
    use_yn          text not null default 'Y',                       -- 사용 여부 Y | N
    created_at      timestamptz not null default now(),              -- 등록 일시
    created_by      text,                                            -- 등록자 login_id
    updated_at      timestamptz,                                     -- 수정 일시
    updated_by      text,                                            -- 수정자 login_id
    constraint warehouse_code_uq unique (warehouse_code),
    constraint warehouse_use_chk check (use_yn in ('Y', 'N'))
);

-- @table location | BAS | 위치(랙·구역) — 창고 아래에 둔다. 재고(lot_stock)가 남은 위치는 지울 수 없다
create table location (
    id             bigserial primary key,                            -- 내부 키
    warehouse_id   bigint not null references warehouse (id),        -- 창고
    location_code  text not null,                                    -- 위치 코드 (창고 안에서 중복 금지)
    location_name  text not null,                                    -- 위치명
    use_yn         text not null default 'Y',                        -- 사용 여부 Y | N
    created_at     timestamptz not null default now(),               -- 등록 일시
    created_by     text,                                             -- 등록자 login_id
    updated_at     timestamptz,                                      -- 수정 일시
    updated_by     text,                                             -- 수정자 login_id
    constraint location_code_uq unique (warehouse_id, location_code),
    constraint location_use_chk check (use_yn in ('Y', 'N'))
);

-- ════════════════════════════════════════════════════════════════════
-- STD 인쇄 기준 — 사양 · 표준 · 판 · 시안 · 견본서 · 예외제품 (판 사용 이력은 WO 뒤에)
-- ════════════════════════════════════════════════════════════════════

-- @table spec_sheet | STD | 제조사양기준서 — 제품별 인쇄 사양. 생산지시서가 불러온다
create table spec_sheet (
    id          bigserial primary key,                               -- 내부 키
    item_id     bigint not null references item (id),                -- 제품 (BAS-010)
    revision    integer not null default 1,                          -- 개정 차수
    title       text not null,                                       -- 제목
    content     jsonb not null default '{}'::jsonb,                  -- 사양 항목 → 값 (양식 미수집 — 항목 이름을 정하지 않는다)
    note        text,                                                -- 비고
    use_yn      text not null default 'Y',                           -- 사용 여부 Y | N — N 이면 지시서에서 불러오지 않는다
    created_at  timestamptz not null default now(),                  -- 등록 일시
    created_by  text,                                                -- 등록자 login_id
    updated_at  timestamptz,                                         -- 수정 일시
    updated_by  text,                                                -- 수정자 login_id
    constraint spec_sheet_rev_uq unique (item_id, revision),
    constraint spec_sheet_use_chk check (use_yn in ('Y', 'N'))
);

-- @table standard | STD | 표준 조건 — 등록·조회만 한다. 적용 규칙은 미확정 (D-519)
create table standard (
    id             bigserial primary key,                            -- 내부 키
    standard_code  text not null,                                    -- 표준 코드 (중복 금지)
    standard_name  text not null,                                    -- 표준명
    content        jsonb not null default '{}'::jsonb,               -- 조건 항목 → 값 (FINE_MES 화면 미수집)
    note           text,                                             -- 비고
    use_yn         text not null default 'Y',                        -- 사용 여부 Y | N
    created_at     timestamptz not null default now(),               -- 등록 일시
    created_by     text,                                             -- 등록자 login_id
    updated_at     timestamptz,                                      -- 수정 일시
    updated_by     text,                                             -- 수정자 login_id
    constraint standard_code_uq unique (standard_code),
    constraint standard_use_chk check (use_yn in ('Y', 'N'))
);

-- @table plate | STD | 인쇄 판 — 보유 판. 사용 이력은 plate_usage
create table plate (
    id          bigserial primary key,                               -- 내부 키
    plate_code  text not null,                                       -- 판 코드 (중복 금지 · 수정 불가)
    plate_name  text not null,                                       -- 판 이름
    item_id     bigint references item (id),                         -- 제품 (없을 수 있다)
    made_on     date,                                                -- 제작일
    storage     text,                                                -- 보관 위치 (글자)
    note        text,                                                -- 비고
    use_yn      text not null default 'Y',                           -- 사용 여부 Y | N
    created_at  timestamptz not null default now(),                  -- 등록 일시
    created_by  text,                                                -- 등록자 login_id
    updated_at  timestamptz,                                         -- 수정 일시
    updated_by  text,                                                -- 수정자 login_id
    constraint plate_code_uq unique (plate_code),
    constraint plate_use_chk check (use_yn in ('Y', 'N'))
);

-- @table artwork | STD | 시안 이미지 — 제품에 연결해 작업지시와 함께 본다
create table artwork (
    id            bigserial primary key,                             -- 내부 키
    item_id       bigint not null references item (id),              -- 제품
    title         text not null,                                     -- 시안 이름
    version       integer not null default 1,                        -- 시안 차수
    file_name     text not null,                                     -- 올린 파일 이름
    content_type  text not null,                                     -- 이미지 형식 (MIME — 이미지가 아니면 422)
    image         bytea not null,                                    -- 이미지 바이트
    note          text,                                              -- 비고
    use_yn        text not null default 'Y',                         -- 사용 여부 Y | N
    created_at    timestamptz not null default now(),                -- 등록 일시
    created_by    text,                                              -- 등록자 login_id
    updated_at    timestamptz,                                       -- 수정 일시
    updated_by    text,                                              -- 수정자 login_id
    constraint artwork_ver_uq unique (item_id, version),
    constraint artwork_image_chk check (content_type like 'image/%'),
    constraint artwork_use_chk check (use_yn in ('Y', 'N'))
);

-- @table sample_sheet | STD | 표준견본서 — 제품별로 만들고 출력한다
create table sample_sheet (
    id          bigserial primary key,                               -- 내부 키
    item_id     bigint not null references item (id),                -- 제품
    title       text not null,                                       -- 제목
    content     jsonb not null default '{}'::jsonb,                  -- 견본서 항목 → 값 (양식 미수집)
    issued_on   date,                                                -- 작성일
    note        text,                                                -- 비고
    use_yn      text not null default 'Y',                           -- 사용 여부 Y | N
    created_at  timestamptz not null default now(),                  -- 등록 일시
    created_by  text,                                                -- 등록자 login_id
    updated_at  timestamptz,                                         -- 수정 일시
    updated_by  text,                                                -- 수정자 login_id
    constraint sample_sheet_use_chk check (use_yn in ('Y', 'N'))
);

-- @table exception_item | STD | 예외제품 지정 — 지정·조회만 한다. 적용 규칙은 미확정 (D-519)
create table exception_item (
    id          bigserial primary key,                               -- 내부 키
    item_id     bigint not null references item (id),                -- 제품 (한 제품에 한 행)
    reason      text not null,                                       -- 예외 사유
    note        text,                                                -- 비고
    use_yn      text not null default 'Y',                           -- 사용 여부 Y | N
    created_at  timestamptz not null default now(),                  -- 등록 일시
    created_by  text,                                                -- 등록자 login_id
    updated_at  timestamptz,                                         -- 수정 일시
    updated_by  text,                                                -- 수정자 login_id
    constraint exception_item_uq unique (item_id),
    constraint exception_item_use_chk check (use_yn in ('Y', 'N'))
);

-- ════════════════════════════════════════════════════════════════════
-- WO 작업지시 — 의뢰(=수주 키) → 지시 → 작업 순서
-- ════════════════════════════════════════════════════════════════════

-- @table production_request | WO | 생산의뢰 — IA 전체의 「수주」. 의뢰번호가 지시 → 일보 → 제품 입고 → 출하의 연결 키
create table production_request (
    id            bigserial primary key,                             -- 내부 키
    request_no    text not null,                                     -- 의뢰번호 numbering.next("REQ") (형식 D-509 · 수정 불가)
    request_date  date not null default current_date,                -- 의뢰일
    customer_id   bigint not null references customer (id),          -- 거래처
    item_id       bigint not null references item (id),              -- 제품 (사용 중지 품목은 고를 수 없다)
    qty           numeric(14,3) not null,                            -- 의뢰 수량
    due_date      date not null,                                     -- 납기
    status        text not null default '확인대기',                  -- 확인대기 → 확정 → 지시완료 | 취소
    note          text,                                              -- 비고 (발주 내용 요약 — 발주서는 FINE_MES 에 남는다)
    created_at    timestamptz not null default now(),                -- 등록 일시
    created_by    text,                                              -- 등록자 login_id
    updated_at    timestamptz,                                       -- 수정 일시
    updated_by    text,                                              -- 수정자 login_id
    constraint production_request_no_uq unique (request_no),
    constraint production_request_qty_chk check (qty > 0),
    constraint production_request_status_chk check (status in ('확인대기', '확정', '지시완료', '취소'))
);
create index production_request_customer_idx on production_request (customer_id);
create index production_request_due_idx on production_request (due_date);

-- @table work_order | WO | 생산지시서 — 의뢰 한 건에서 만든다. 지시번호는 불출·제품 입고에서 고르는 값
create table work_order (
    id              bigserial primary key,                           -- 내부 키
    work_order_no   text not null,                                   -- 지시번호 numbering.next("WO") (형식 D-509 · 수정 불가)
    request_id      bigint not null references production_request (id), -- 생산의뢰 (수정 불가)
    item_id         bigint not null references item (id),            -- 제품 (의뢰에서 복사)
    spec_sheet_id   bigint references spec_sheet (id),               -- 불러온 제조사양기준서 (STD-010)
    artwork_id      bigint references artwork (id),                  -- 불러온 시안 (STD-040)
    qty             numeric(14,3) not null,                          -- 지시 수량
    equipment_code  text,                                            -- 설비 (sys_common_code 그룹 설비)
    planned_on      date,                                            -- 생산 예정일
    status          text not null default '발행',                    -- 발행 → 진행 → 완료 | 취소
    note            text,                                            -- 비고
    created_at      timestamptz not null default now(),              -- 등록 일시
    created_by      text,                                            -- 등록자 login_id
    updated_at      timestamptz,                                     -- 수정 일시
    updated_by      text,                                            -- 수정자 login_id
    constraint work_order_no_uq unique (work_order_no),
    constraint work_order_qty_chk check (qty > 0),
    constraint work_order_status_chk check (status in ('발행', '진행', '완료', '취소'))
);
create index work_order_request_idx on work_order (request_id);

-- @table work_sequence | WO | 작업 순서 — 설비별로 지시의 순서를 정한다. 같은 설비 안에서 옮긴다
create table work_sequence (
    id              bigserial primary key,                           -- 내부 키
    work_order_id   bigint not null references work_order (id),      -- 생산지시 (한 지시에 한 행)
    equipment_code  text not null,                                   -- 설비 (sys_common_code 그룹 설비)
    seq_no          integer not null,                                -- 설비 안의 순서 (1부터)
    created_at      timestamptz not null default now(),              -- 등록 일시
    created_by      text,                                            -- 등록자 login_id
    updated_at      timestamptz,                                     -- 수정 일시
    updated_by      text,                                            -- 수정자 login_id
    constraint work_sequence_order_uq unique (work_order_id),
    constraint work_sequence_slot_uq unique (equipment_code, seq_no) deferrable initially deferred,
    constraint work_sequence_seq_chk check (seq_no > 0)
);

-- @table plate_usage | STD | 판 사용 이력 — 판을 쓴 지시·날짜 한 행 (지시를 참조하므로 WO 뒤에 만든다)
create table plate_usage (
    id             bigserial primary key,                            -- 내부 키
    plate_id       bigint not null references plate (id),            -- 판
    work_order_id  bigint references work_order (id),                -- 사용한 생산지시 (없을 수 있다)
    used_on        date not null,                                    -- 사용일
    note           text,                                             -- 비고
    created_at     timestamptz not null default now(),               -- 등록 일시
    created_by     text,                                             -- 등록자 login_id
    updated_at     timestamptz,                                      -- 수정 일시
    updated_by     text,                                             -- 수정자 login_id
    handed_to      text,                                             -- 현장에서 받은 사람 (전달 · D-536)
    returned_on    date,                                             -- 회수일 — 비어 있으면 현장에 나가 있다 (D-536)
    returned_by    text,                                             -- 회수를 기록한 login_id (D-536)
    return_note    text,                                             -- 회수 비고 (판 상태 등 · D-536)
    constraint plate_usage_return_chk check (returned_on is null or returned_on >= used_on)
);
create index plate_usage_plate_idx on plate_usage (plate_id);

-- ════════════════════════════════════════════════════════════════════
-- MAT 자재·입고 — 원자재 입고 LOT · 불출 · 제품 LOT · 제품 입고 (추적 척추의 몸통)
-- 입고 행 자체가 사실이라 상태가 없다. 취소는 지우지 않고 canceled_at 으로 남긴다(MAT-040)
-- ════════════════════════════════════════════════════════════════════

-- @table material_receipt | MAT | 원자재 입고 헤더 — 공급사 · 입고일. LOT 는 material_lot 행
create table material_receipt (
    id             bigserial primary key,                            -- 내부 키
    supplier_name  text not null,                                    -- 공급사 (글자 — 공급사 기준정보는 정본에 없다)
    received_on    date not null default current_date,               -- 입고일
    note           text,                                             -- 비고
    canceled_at    timestamptz,                                      -- 취소 일시 (지우지 않고 표시만 — MAT-040)
    canceled_by    text,                                             -- 취소자 login_id
    created_at     timestamptz not null default now(),               -- 등록 일시
    created_by     text,                                             -- 등록자 login_id
    updated_at     timestamptz,                                      -- 수정 일시
    updated_by     text,                                             -- 수정자 login_id
    receipt_kind   text not null default 'raw',                      -- 입고 구분 (원자재 · 부재료 · 소모품 · 외주가공)
    submission_id uuid, -- 입고 중복 제출 방지
    outsource_process text, -- 외주 공정
    outsource_ref text, -- 외주 의뢰번호
    constraint material_receipt_kind_chk check (receipt_kind in ('raw', 'auxiliary', 'consumables', 'outsourcing'))
);
create unique index receipt_submission_uq on material_receipt(submission_id);

-- @table material_lot | MAT | 원자재 입고 LOT — 추적 척추의 맨 앞. 입고 직후 lot_stock 에 검사대기로 잡힌다
create table material_lot (
    inspection_required boolean not null default true, -- 입고 시 검사 정책
    requested_qty numeric(14,3), -- 외주 의뢰 수량
    id               bigserial primary key,                          -- 내부 키
    lot_no           text not null,                                  -- 입고 LOT 번호 numbering.next("MLOT") · 분할 LOT 는 원 번호 + -01 (D-509 · 수정 불가)
    receipt_id       bigint not null references material_receipt (id), -- 입고 헤더
    item_id          bigint not null references item (id),           -- 원자재 품목
    qty              numeric(14,3) not null,                         -- 입고 수량 (분할 LOT 는 나눈 수량). 현재고는 lot_stock
    supplier_lot_no  text,                                           -- 공급사 LOT 번호
    parent_lot_id    bigint references material_lot (id),            -- 분할 원 LOT (INV-020) — 없으면 입고 LOT
    canceled_at      timestamptz,                                    -- 취소 일시
    canceled_by      text,                                           -- 취소자 login_id
    created_at       timestamptz not null default now(),             -- 등록 일시
    created_by       text,                                           -- 등록자 login_id
    updated_at       timestamptz,                                    -- 수정 일시
    updated_by       text,                                           -- 수정자 login_id
    unit_price       numeric(14,3),                                 -- 원 입고 LOT의 입고 단가 (원)
    constraint material_lot_unit_price_chk check (unit_price >= 0),
    constraint material_lot_no_uq unique (lot_no),
    constraint material_lot_qty_chk check (qty > 0),
    constraint material_lot_parent_chk check (parent_lot_id is distinct from id)
);
create index material_lot_receipt_idx on material_lot (receipt_id);
create index material_lot_parent_idx on material_lot (parent_lot_id);

-- @table material_receipt_close | MAT | 자재 입고 월마감
create table material_receipt_close (
    month_start date primary key,                                    -- 마감 대상 월의 첫날
    closed_at   timestamptz not null default clock_timestamp(),       -- 마감 일시
    closed_by   text not null,                                       -- 마감자 로그인 ID
    constraint material_receipt_close_month_chk check (extract(day from month_start) = 1)
);

-- @table material_receipt_correction | MAT | 마감 후 자재 입고 변경 이력
create table material_receipt_correction (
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
create index material_receipt_correction_receipt_idx on material_receipt_correction (receipt_id, id desc);

-- @table material_issue | MAT | 불출 헤더 — 불출일. LOT·지시·수량은 material_issue_line
create table material_issue (
    id           bigserial primary key,                              -- 내부 키
    issued_on    date not null default current_date,                 -- 불출일
    note         text,                                               -- 비고
    canceled_at  timestamptz,                                        -- 취소 일시 (지우지 않고 표시만 — MAT-040)
    canceled_by  text,                                               -- 취소자 login_id
    created_at   timestamptz not null default now(),                 -- 등록 일시
    created_by   text,                                               -- 등록자 login_id
    updated_at   timestamptz,                                        -- 수정 일시
    updated_by   text                                                -- 수정자 login_id
);

-- @table material_issue_line | MAT | 불출 행 — 원자재 LOT → 생산지시. 추적 척추 첫 고리 (가용 LOT 만 · 가용 수량 안에서)
create table material_issue_line (
    id               bigserial primary key,                          -- 내부 키
    issue_id         bigint not null references material_issue (id), -- 불출 헤더
    material_lot_id  bigint not null references material_lot (id),   -- 불출한 원자재 LOT (검사대기·보류 LOT 는 422)
    work_order_id    bigint not null references work_order (id),     -- 생산지시 (지시서 목록에서 고른다)
    location_id      bigint not null references location (id),       -- 꺼낸 위치 (lot_stock 의 키)
    qty              numeric(14,3) not null,                         -- 불출 수량 (가용 수량 이하)
    created_at       timestamptz not null default now(),             -- 등록 일시
    created_by       text,                                           -- 등록자 login_id
    updated_at       timestamptz,                                    -- 수정 일시
    updated_by       text,                                           -- 수정자 login_id
    constraint material_issue_line_qty_chk check (qty > 0)
);
create index material_issue_line_issue_idx on material_issue_line (issue_id);
create index material_issue_line_lot_idx on material_issue_line (material_lot_id);
create index material_issue_line_wo_idx on material_issue_line (work_order_id);

-- @table product_lot | MAT | 제품 LOT — 지시번호와 묶여 LOT 추적에 쓰인다. 분할 LOT 는 parent_lot_id + stock_move
create table product_lot (
    id             bigserial primary key,                            -- 내부 키
    lot_no         text not null,                                    -- 제품 LOT 번호 numbering.next("PLOT") · 분할 LOT 는 원 번호 + -01 (D-509 · 수정 불가)
    item_id        bigint not null references item (id),             -- 제품 품목
    work_order_id  bigint not null references work_order (id),       -- 생산지시 (분할 LOT 는 원 LOT 의 지시 · 수정 불가)
    parent_lot_id  bigint references product_lot (id),               -- 분할 원 LOT (INV-020) — 없으면 입고 LOT
    qty            numeric(14,3) not null,                           -- 생성 수량 (분할 LOT 는 나눈 수량). 현재고는 lot_stock
    created_at     timestamptz not null default now(),               -- 등록 일시
    created_by     text,                                             -- 등록자 login_id
    updated_at     timestamptz,                                      -- 수정 일시
    updated_by     text,                                             -- 수정자 login_id
    constraint product_lot_no_uq unique (lot_no),
    constraint product_lot_wo_uq unique (id, work_order_id),
    constraint product_lot_qty_chk check (qty > 0),
    constraint product_lot_parent_chk check (parent_lot_id is distinct from id)
);
create index product_lot_wo_idx on product_lot (work_order_id);
create index product_lot_parent_idx on product_lot (parent_lot_id);

-- @table product_receipt | MAT | 제품 입고 — 생산지시 → 제품 LOT. 추적 척추 둘째 고리. 기본 수량 = 일보 완료 수량
create table product_receipt (
    id              bigserial primary key,                           -- 내부 키
    work_order_id   bigint not null references work_order (id),      -- 생산지시 (수정 불가)
    product_lot_id  bigint not null references product_lot (id),     -- 만든 제품 LOT (입고 한 건에 LOT 하나)
    location_id     bigint not null references location (id),        -- 입고 위치 (lot_stock 의 키)
    qty             numeric(14,3) not null,                          -- 입고 수량
    received_on     date not null default current_date,              -- 입고일
    note            text,                                            -- 비고
    canceled_at     timestamptz,                                     -- 취소 일시 (지우지 않고 표시만 — MAT-040)
    canceled_by     text,                                            -- 취소자 login_id
    created_at      timestamptz not null default now(),              -- 등록 일시
    created_by      text,                                            -- 등록자 login_id
    updated_at      timestamptz,                                     -- 수정 일시
    updated_by      text,                                            -- 수정자 login_id
    constraint product_receipt_lot_uq unique (product_lot_id),
    constraint product_receipt_lot_wo_fk foreign key (product_lot_id, work_order_id) references product_lot (id, work_order_id),
    constraint product_receipt_qty_chk check (qty > 0)
);
create index product_receipt_wo_idx on product_receipt (work_order_id);

-- ════════════════════════════════════════════════════════════════════
-- PRD 생산일보 · INS 검사일보 — 지시 × 일자 (× 설비)
-- ════════════════════════════════════════════════════════════════════

-- @table production_daily | PRD | 생산일보 — 지시 × 일자 × 설비 한 행. 로스율 산식은 미확정 (D-519)
create table production_daily (
    id              bigserial primary key,                           -- 내부 키
    work_order_id   bigint not null references work_order (id),      -- 생산지시 (수정 불가)
    work_date       date not null,                                   -- 일자 (수정 불가)
    equipment_code  text not null,                                   -- 설비 (sys_common_code 그룹 설비 · 수정 불가)
    produced_qty    numeric(14,3) not null default 0,                -- 생산 수량 (투입 기준)
    good_qty        numeric(14,3) not null default 0,                -- 완료(양품) 수량 — 제품 입고의 기본값
    loss_qty        numeric(14,3) not null default 0,                -- 로스 수량
    run_minutes     integer,                                         -- 가동 시간(분) — 가동률 원천
    stop_minutes    integer,                                         -- 정지 시간(분)
    note            text,                                            -- 비고
    created_at      timestamptz not null default now(),              -- 등록 일시
    created_by      text,                                            -- 등록자 login_id
    updated_at      timestamptz,                                     -- 수정 일시
    updated_by      text,                                            -- 수정자 login_id
    constraint production_daily_key_uq unique (work_order_id, work_date, equipment_code),
    constraint production_daily_qty_chk check (produced_qty >= 0 and good_qty >= 0 and loss_qty >= 0),
    constraint production_daily_min_chk check (coalesce(run_minutes, 0) >= 0 and coalesce(stop_minutes, 0) >= 0)
);
create index production_daily_date_idx on production_daily (work_date);

-- @table inspection_daily | INS | 검사일보 — 공정 검사(지시 × 일자). 입고검사·제품검사 판정(QC)과는 다른 기록
create table inspection_daily (
    id             bigserial primary key,                            -- 내부 키
    work_order_id  bigint not null references work_order (id),       -- 생산지시
    work_date      date not null,                                    -- 일자
    inspected_qty  numeric(14,3) not null default 0,                 -- 검사 수량
    defect_qty     numeric(14,3) not null default 0,                 -- 불량 수량 (합)
    defects        jsonb not null default '{}'::jsonb,               -- 불량유형 코드(sys_common_code 그룹 불량유형) → 수량
    note           text,                                             -- 비고
    created_at     timestamptz not null default now(),               -- 등록 일시
    created_by     text,                                             -- 등록자 login_id
    updated_at     timestamptz,                                      -- 수정 일시
    updated_by     text,                                             -- 수정자 login_id
    constraint inspection_daily_key_uq unique (work_order_id, work_date),
    constraint inspection_daily_qty_chk check (inspected_qty >= 0 and defect_qty >= 0 and defect_qty <= inspected_qty)
);
create index inspection_daily_date_idx on inspection_daily (work_date);

-- ════════════════════════════════════════════════════════════════════
-- QC 품질 검사 — 판정은 새 행. LOT 의 판정 = 가장 큰 seq 행 (D-515)
-- ════════════════════════════════════════════════════════════════════

-- @table incoming_inspection | QC | 입고검사 판정 — 원자재 LOT 마다 차수(seq). 합격 → lot_stock 가용, 불합격 → 보류
create table incoming_inspection (
    id               bigserial primary key,                          -- 내부 키
    material_lot_id  bigint not null references material_lot (id),   -- 원자재 LOT
    seq              integer not null,                               -- 판정 차수 (1 = 첫 판정, 2 이상 = 재판정)
    result           text not null,                                  -- 합격 | 불합격
    items            jsonb not null default '{}'::jsonb,             -- 검사 항목 → 값 (항목 미수집)
    inspected_at     timestamptz not null default now(),             -- 판정 일시
    inspector        text,                                           -- 판정자 login_id
    note             text,                                           -- 비고
    created_at       timestamptz not null default now(),             -- 등록 일시
    created_by       text,                                           -- 등록자 login_id
    updated_at       timestamptz,                                    -- 수정 일시 (판정 행은 고치지 않는다 — 재판정은 새 행)
    updated_by       text,                                           -- 수정자 login_id
    constraint incoming_inspection_seq_uq unique (material_lot_id, seq),
    constraint incoming_inspection_seq_chk check (seq > 0),
    constraint incoming_inspection_result_chk check (result in ('합격', '불합격'))
);

-- @table product_inspection | QC | 제품검사 판정 — 제품 LOT 마다 차수(seq). 미판정·불합격 LOT 는 출하 확정 불가
create table product_inspection (
    id              bigserial primary key,                           -- 내부 키
    product_lot_id  bigint not null references product_lot (id),     -- 제품 LOT
    seq             integer not null,                                -- 판정 차수 (1 = 첫 판정, 2 이상 = 재판정)
    result          text not null,                                   -- 합격 | 불합격
    items           jsonb not null default '{}'::jsonb,              -- 검사 결과 항목 → 값 (항목 미수집)
    inspected_at    timestamptz not null default now(),              -- 판정 일시
    inspector       text,                                            -- 판정자 login_id
    note            text,                                            -- 비고
    created_at      timestamptz not null default now(),              -- 등록 일시
    created_by      text,                                            -- 등록자 login_id
    updated_at      timestamptz,                                     -- 수정 일시 (판정 행은 고치지 않는다 — 재판정은 새 행)
    updated_by      text,                                            -- 수정자 login_id
    inspected_qty   numeric(14,3),                                   -- 최종검수 수량 (선택 · D-538)
    defect_qty      numeric(14,3),                                   -- 불량 수량 — 유형별 합 (선택 · D-538)
    defects         jsonb not null default '{}'::jsonb,              -- 불량유형 코드 → 수량 (공통코드 불량유형 · D-538)
    constraint product_inspection_seq_uq unique (product_lot_id, seq),
    constraint product_inspection_seq_chk check (seq > 0),
    constraint product_inspection_result_chk check (result in ('합격', '불합격')),
    constraint product_inspection_qty_chk check ((inspected_qty is null or inspected_qty >= 0) and (defect_qty is null or defect_qty >= 0)
             and (inspected_qty is null or defect_qty is null or defect_qty <= inspected_qty))
);

-- ════════════════════════════════════════════════════════════════════
-- INV 재고 — LOT × 위치의 현재고 · 이동 · 조정(불변)
-- ════════════════════════════════════════════════════════════════════

-- @table lot_stock | INV | LOT 재고 — (구분, LOT, 위치) 한 행. 가용 수량 = qty − allocated_qty (D-510)
create table lot_stock (
    id             bigserial primary key,                            -- 내부 키
    lot_kind       text not null,                                    -- LOT 구분: 원자재 (material_lot.id) | 제품 (product_lot.id)
    lot_id         bigint not null,                                  -- LOT 키 — lot_kind 가 가리키는 테이블의 id (다형 키라 FK 없음)
    location_id    bigint not null references location (id),         -- 위치
    qty            numeric(14,3) not null,                           -- 현재고 — 입고 +, 불출·이동·출하 확정 −, 조정은 실사 수량으로
    allocated_qty  numeric(14,3) not null default 0,                 -- 출하 지시 할당량 (SHP-010 이 잡고 SHP-020 확정이 qty 와 함께 줄인다)
    status         text not null default '검사대기',                 -- 검사대기 → 가용 | 보류 (QC 판정 · 재판정이 바꾼다)
    created_at     timestamptz not null default now(),               -- 등록 일시
    created_by     text,                                             -- 등록자 login_id
    updated_at     timestamptz,                                      -- 수정 일시
    updated_by     text,                                             -- 수정자 login_id
    constraint lot_stock_key_uq unique (lot_kind, lot_id, location_id),
    constraint lot_stock_kind_chk check (lot_kind in ('원자재', '제품')),
    constraint lot_stock_status_chk check (status in ('가용', '검사대기', '보류')),
    constraint lot_stock_qty_chk check (qty >= 0),
    constraint lot_stock_alloc_chk check (allocated_qty >= 0 and allocated_qty <= qty)
);
create index lot_stock_location_idx on lot_stock (location_id);

-- @table stock_move | INV | 재고 이동 — 불출 · 위치 이동 · LOT 분할 · 출하 확정 한 행씩. 분할 LOT 는 source_lot_id 로 원 LOT 에 잇는다
create table stock_move (
    id                bigserial primary key,                         -- 내부 키
    move_kind         text not null,                                 -- 불출 | 불출 취소 | 이동 | 분할 | 출하
    lot_kind          text not null,                                 -- LOT 구분: 원자재 | 제품
    lot_id            bigint not null,                               -- 옮긴 LOT (분할이면 새 LOT)
    source_lot_id     bigint,                                        -- 분할 원 LOT (분할일 때만)
    from_location_id  bigint references location (id),              -- 출발 위치 (없으면 밖에서 들어옴)
    to_location_id    bigint references location (id),              -- 도착 위치 (없으면 밖으로 나감 — 불출·출하)
    qty               numeric(14,3) not null,                        -- 이동 수량 (가용 수량 이하)
    ref_table         text,                                          -- 원천 행의 테이블 (material_issue_line · shipment_order …)
    ref_id            bigint,                                        -- 원천 행의 id
    moved_at          timestamptz not null default now(),            -- 이동 일시
    note              text,                                          -- 비고
    created_at        timestamptz not null default now(),            -- 등록 일시
    created_by        text,                                          -- 등록자 login_id
    updated_at        timestamptz,                                   -- 수정 일시
    updated_by        text,                                          -- 수정자 login_id
    constraint stock_move_kind_chk check (move_kind in ('불출', '불출 취소', '이동', '분할', '출하')),
    constraint stock_move_lot_kind_chk check (lot_kind in ('원자재', '제품')),
    constraint stock_move_qty_chk check (qty > 0),
    constraint stock_move_where_chk check (from_location_id is not null or to_location_id is not null),
    constraint stock_move_split_chk check ((move_kind = '분할') = (source_lot_id is not null))
);
create index stock_move_lot_idx on stock_move (lot_kind, lot_id);
create index stock_move_source_idx on stock_move (lot_kind, source_lot_id) where source_lot_id is not null;

-- @table stock_adjust | INV | 재고 조정 — 실사 수량 · 차이 사유(필수). 불변 이력: UPDATE · DELETE 는 트리거가 막는다
create table stock_adjust (
    id           bigserial primary key,                              -- 내부 키
    lot_kind     text not null,                                      -- LOT 구분: 원자재 | 제품
    lot_id       bigint not null,                                    -- LOT 키
    location_id  bigint not null references location (id),           -- 위치
    book_qty     numeric(14,3) not null,                             -- 조정 전 장부 수량 (lot_stock.qty)
    actual_qty   numeric(14,3) not null,                             -- 실사 수량 — lot_stock.qty 가 이 값이 된다
    diff_qty     numeric(14,3) generated always as (actual_qty - book_qty) stored, -- 차이 = 실사 − 장부
    reason       text not null,                                      -- 차이 사유 (필수 — 빈 글자 금지)
    adjusted_at  timestamptz not null default now(),                 -- 조정 일시
    created_at   timestamptz not null default now(),                 -- 등록 일시
    created_by   text,                                               -- 등록자 login_id
    constraint stock_adjust_kind_chk check (lot_kind in ('원자재', '제품')),
    constraint stock_adjust_qty_chk check (book_qty >= 0 and actual_qty >= 0),
    constraint stock_adjust_reason_chk check (btrim(reason) <> '')
);
create index stock_adjust_lot_idx on stock_adjust (lot_kind, lot_id);

-- ════════════════════════════════════════════════════════════════════
-- SHP 출하 — 출하 지시(할당) → 확정 · 확정 후 반품·정정(불변)
-- ════════════════════════════════════════════════════════════════════

-- @table shipment_order | SHP | 출하 지시 — 영업부가 등록하고 출하실이 확정한다. 의뢰번호가 있으면 납기 준수율을 낸다
create table shipment_order (
    id            bigserial primary key,                             -- 내부 키
    shipment_no   text not null,                                     -- 출하 번호 numbering.next("SHP") (형식 D-509 · 수정 불가)
    request_id    bigint references production_request (id),         -- 생산의뢰 (공정 이관 시 — 없을 수 있다)
    customer_id   bigint not null references customer (id),          -- 거래처
    due_date      date not null,                                     -- 납기
    status        text not null default '지시',                      -- 지시 → 확정 | 취소 (확정된 출하는 고치지 않는다)
    confirmed_at  timestamptz,                                       -- 확정 일시
    confirmed_by  text,                                              -- 확정자 login_id
    note          text,                                              -- 비고
    created_at    timestamptz not null default now(),                -- 등록 일시
    created_by    text,                                              -- 등록자 login_id
    updated_at    timestamptz,                                       -- 수정 일시
    updated_by    text,                                              -- 수정자 login_id
    ship_to_id      bigint references customer_ship_to (id),         -- 납품처 (없으면 거래처 주소 · D-537)
    delivery_method text,                                            -- 배송 방법 (택배 · 퀵서비스 등 — 글자 그대로 · D-537)
    delivery_ref    text,                                            -- 송장 번호 · 배송 참조 (D-537)
    delivery_fee    numeric(16,2),                                   -- 운임 (원) — 물류 월마감 대조용 (D-537)
    constraint shipment_order_no_uq unique (shipment_no),
    constraint shipment_order_status_chk check (status in ('지시', '확정', '취소')),
    constraint shipment_order_confirm_chk check ((status = '확정') = (confirmed_at is not null)),
    constraint shipment_order_fee_chk check (delivery_fee is null or delivery_fee >= 0)
);
create index shipment_order_request_idx on shipment_order (request_id);
create index shipment_order_ship_to_idx on shipment_order (ship_to_id);
create index shipment_order_customer_idx on shipment_order (customer_id);

-- @table shipment_line | SHP | 출하 행 — 출하 지시 → 제품 LOT(위치). 추적 척추 마지막 고리. 할당 = 이 행의 qty
create table shipment_line (
    id                 bigserial primary key,                        -- 내부 키
    shipment_order_id  bigint not null references shipment_order (id), -- 출하 지시
    product_lot_id     bigint not null references product_lot (id),  -- 할당한 제품 LOT
    location_id        bigint not null references location (id),     -- 할당한 위치 (lot_stock 의 키)
    qty                numeric(14,3) not null,                       -- 할당·출하 수량 (가용 수량 이하)
    created_at         timestamptz not null default now(),           -- 등록 일시
    created_by         text,                                         -- 등록자 login_id
    updated_at         timestamptz,                                  -- 수정 일시
    updated_by         text,                                         -- 수정자 login_id
    constraint shipment_line_lot_uq unique (shipment_order_id, product_lot_id, location_id),
    constraint shipment_line_qty_chk check (qty > 0)
);
create index shipment_line_lot_idx on shipment_line (product_lot_id);

-- @table shipment_adjust | SHP | 반품·정정 — 확정 후 정정은 이 행으로만. 불변 이력 · 재고는 바꾸지 않는다 (D-515)
create table shipment_adjust (
    id                 bigserial primary key,                        -- 내부 키
    shipment_order_id  bigint not null references shipment_order (id), -- 원 출하 (확정된 출하만)
    kind               text not null,                                -- 구분: 반품 | 정정
    qty                numeric(14,3) not null,                       -- 수량 — 음수 = 반품(줄어든 수량), 양수 = 정정으로 늘어난 수량
    reason             text not null,                                -- 사유 (필수 — 빈 글자 금지)
    product_lot_id     bigint references product_lot (id),           -- 대상 제품 LOT (없을 수 있다)
    created_at         timestamptz not null default now(),           -- 등록 일시
    created_by         text,                                         -- 등록자 login_id
    constraint shipment_adjust_kind_chk check (kind in ('반품', '정정')),
    constraint shipment_adjust_qty_chk check (qty <> 0),
    constraint shipment_adjust_reason_chk check (btrim(reason) <> '')
);
create index shipment_adjust_order_idx on shipment_adjust (shipment_order_id);

-- ════════════════════════════════════════════════════════════════════
-- COL 수금리포트 — ERP 수금현황 업로드 회차 · 행 · 매핑. MES 는 수금을 고치지 않는다
-- ════════════════════════════════════════════════════════════════════

-- @table erp_upload_batch | COL | ERP 업로드 회차 — 같은 기준 기간을 다시 올리면 새 회차가 반영, 이전 회차는 교체로 남는다
create table erp_upload_batch (
    id           bigserial primary key,                              -- 내부 키
    batch_no     text not null,                                      -- 회차 번호 numbering.next("ERP") (형식 D-509)
    period_from  date not null,                                      -- 기준 기간 시작
    period_to    date not null,                                      -- 기준 기간 끝
    round_no     integer not null,                                   -- 그 기간의 회차 (1부터)
    status       text not null default '반영',                       -- 반영 → 교체 (새 회차가 올라오면)
    replaced_by  bigint references erp_upload_batch (id),            -- 이 회차를 교체한 새 회차
    source_file  text not null,                                      -- 올린 파일 이름
    row_count    integer not null default 0,                         -- 읽은 행 수
    error_count  integer not null default 0,                         -- 오류·미매핑 행 수 (반영에서 뺀다)
    uploaded_at  timestamptz not null default now(),                 -- 업로드 일시
    created_at   timestamptz not null default now(),                 -- 등록 일시
    created_by   text,                                               -- 등록자 login_id
    updated_at   timestamptz,                                        -- 수정 일시 (교체 표시)
    updated_by   text,                                               -- 수정자 login_id
    constraint erp_upload_batch_no_uq unique (batch_no),
    constraint erp_upload_batch_round_uq unique (period_from, period_to, round_no),
    constraint erp_upload_batch_status_chk check (status in ('반영', '교체')),
    constraint erp_upload_batch_period_chk check (period_from <= period_to),
    constraint erp_upload_batch_replace_chk check ((status = '교체') = (replaced_by is not null))
);
create unique index erp_upload_batch_live_uq on erp_upload_batch (period_from, period_to) where status = '반영';

-- @table erp_upload_row | COL | ERP 업로드 행 — 원문(raw) · 매핑 적용 값(parsed) · 오류. error 가 있으면 반영에서 뺀다
create table erp_upload_row (
    id          bigserial primary key,                               -- 내부 키
    batch_id    bigint not null references erp_upload_batch (id),    -- 업로드 회차
    row_no      integer not null,                                    -- 엑셀 행 번호
    raw         jsonb not null,                                      -- 원문 열 이름 → 글자 (양식 변환 없이 그대로)
    parsed      jsonb,                                               -- erp_column_map 적용 값 (customer_code · txn_date · sales_amount · collected_amount · balance_amount · method · bill_due_date — D-516)
    error       text,                                                -- 오류 사유 (필수 열 · 형식 · 거래처 미매핑). 있으면 반영 제외
    created_at  timestamptz not null default now(),                  -- 등록 일시
    created_by  text,                                                -- 등록자 login_id
    updated_at  timestamptz,                                         -- 수정 일시 (매핑 뒤 재반영)
    updated_by  text,                                                -- 수정자 login_id
    constraint erp_upload_row_no_uq unique (batch_id, row_no)
);

-- @table erp_customer_map | COL | ERP 거래처코드 ↔ MES 거래처 — 출하(MES)와 수금(ERP)을 잇는 유일한 키
create table erp_customer_map (
    id           bigserial primary key,                              -- 내부 키
    erp_code     text not null,                                      -- ERP 거래처코드 (ERP 코드 하나에 MES 거래처 하나)
    erp_name     text,                                               -- ERP 거래처명 (참고)
    customer_id  bigint not null references customer (id),           -- MES 거래처
    use_yn       text not null default 'Y',                          -- 사용 여부 Y | N
    created_at   timestamptz not null default now(),                 -- 등록 일시
    created_by   text,                                               -- 등록자 login_id
    updated_at   timestamptz,                                        -- 수정 일시
    updated_by   text,                                               -- 수정자 login_id
    constraint erp_customer_map_code_uq unique (erp_code),
    constraint erp_customer_map_use_chk check (use_yn in ('Y', 'N'))
);

-- @table erp_column_map | COL | ERP 엑셀 열 매핑 — 처음 한 번 저장하면 다음 업로드부터 자동 적용 (열 구성 미확정 D-516)
create table erp_column_map (
    id           bigserial primary key,                              -- 내부 키
    field        text not null,                                      -- MES 항목 (customer_code · txn_date · sales_amount · collected_amount · balance_amount · method · bill_due_date)
    column_name  text not null,                                      -- ERP 엑셀의 열 이름
    created_at   timestamptz not null default now(),                 -- 등록 일시
    created_by   text,                                               -- 등록자 login_id
    updated_at   timestamptz,                                        -- 수정 일시
    updated_by   text,                                               -- 수정자 login_id
    constraint erp_column_map_field_uq unique (field)
);

-- ════════════════════════════════════════════════════════════════════
-- MGT 경영관리 — 목표 · 경보 · 위험/조치 · ERP 재무회차 (D-531)
-- ════════════════════════════════════════════════════════════════════

-- @table management_metric | MGT | 경영 지표 사전 — 단위·방향성과 dashboard 집계 키를 한 곳에서 정한다
create table management_metric (
    metric_key   text primary key,                                   -- 지표 키 (예 orders.qty · shipment.due_rate)
    metric_name  text not null,                                      -- 표시 이름
    unit         text not null default '',                           -- 단위
    direction    text not null,                                      -- 높을수록 좋음 | 낮을수록 좋음 | 범위 내 정상
    source_key   text not null,                                      -- dashboard 읽기 모델의 원천 키
    use_yn       text not null default 'Y',                          -- 사용 여부 Y | N
    created_at   timestamptz not null default now(),                 -- 등록 일시
    created_by   text,                                               -- 등록자 login_id
    updated_at   timestamptz,                                        -- 수정 일시
    updated_by   text,                                               -- 수정자 login_id
    constraint management_metric_name_uq unique (metric_name),
    constraint management_metric_direction_chk check (direction in ('높을수록 좋음', '낮을수록 좋음', '범위 내 정상')),
    constraint management_metric_use_chk check (use_yn in ('Y', 'N'))
);

-- @table management_target | MGT | 경영 목표 식별자 — 같은 지표·기간·범위의 유효 목표는 하나
create table management_target (
    id           bigserial primary key,                              -- 내부 키
    metric_key   text not null references management_metric (metric_key), -- 경영 지표
    period_kind  text not null,                                      -- 연간 | 월간 | 주간
    period_from  date not null,                                      -- 적용 시작일
    period_to    date not null,                                      -- 적용 종료일
    scope_kind   text not null default 'company',                    -- company | department | customer | item | equipment | warehouse
    scope_key    text,                                               -- 범위 업무 키 (company 는 null)
    status       text not null default '사용',                       -- 사용 | 중지
    created_at   timestamptz not null default now(),                 -- 등록 일시
    created_by   text,                                               -- 등록자 login_id
    updated_at   timestamptz,                                        -- 수정 일시
    updated_by   text,                                               -- 수정자 login_id
    constraint management_target_period_chk check (period_kind in ('연간', '월간', '주간')),
    constraint management_target_dates_chk check (period_from <= period_to),
    constraint management_target_scope_chk check (
        (scope_kind = 'company' and scope_key is null) or
        (scope_kind in ('department', 'customer', 'item', 'equipment', 'warehouse') and scope_key is not null)),
    constraint management_target_status_chk check (status in ('사용', '중지'))
);
create unique index management_target_active_uq
    on management_target (metric_key, period_kind, period_from, period_to, scope_kind, coalesce(scope_key, ''))
    where status = '사용';

-- @table management_target_version | MGT | 목표 버전 이력 — 변경은 새 행으로만 남긴다
create table management_target_version (
    id             bigserial primary key,                            -- 내부 키
    target_id      bigint not null references management_target (id), -- 목표 식별자
    version_no     integer not null,                                 -- 버전 번호
    target_value   numeric(18,4) not null,                           -- 목표값
    range_min      numeric(18,4),                                    -- 범위형 최솟값
    range_max      numeric(18,4),                                    -- 범위형 최댓값
    change_reason  text not null,                                    -- 변경 사유
    created_at     timestamptz not null default now(),               -- 등록 일시
    created_by     text,                                             -- 등록자 login_id
    constraint management_target_version_uq unique (target_id, version_no),
    constraint management_target_version_range_chk check (
        (range_min is null and range_max is null) or
        (range_min is not null and range_max is not null and range_min <= range_max))
);

-- @table management_threshold | MGT | 지표별 주의·위험 경보기준 — 확정된 행만 위험 판정에 사용
create table management_threshold (
    id           bigserial primary key,                              -- 내부 키
    metric_key   text not null references management_metric (metric_key), -- 경영 지표
    level        text not null,                                      -- 주의 | 위험
    compare_op   text not null,                                      -- gt | gte | lt | lte | outside
    value_min    numeric(18,4),                                      -- 기준 최솟값 또는 단일값
    value_max    numeric(18,4),                                      -- 범위 최댓값
    period_from  date not null,                                      -- 적용 시작일
    period_to    date not null,                                      -- 적용 종료일
    scope_kind   text not null default 'company',                    -- 적용 범위 종류
    scope_key    text,                                               -- 적용 범위 업무 키
    status       text not null default '사용',                       -- 사용 | 중지
    created_at   timestamptz not null default now(),                 -- 등록 일시
    created_by   text,                                               -- 등록자 login_id
    updated_at   timestamptz,                                        -- 수정 일시
    updated_by   text,                                               -- 수정자 login_id
    constraint management_threshold_level_chk check (level in ('주의', '위험')),
    constraint management_threshold_op_chk check (compare_op in ('gt', 'gte', 'lt', 'lte', 'outside')),
    constraint management_threshold_value_chk check (value_min is not null and (compare_op <> 'outside' or value_max is not null)),
    constraint management_threshold_dates_chk check (period_from <= period_to),
    constraint management_threshold_scope_chk check (
        (scope_kind = 'company' and scope_key is null) or
        (scope_kind in ('department', 'customer', 'item', 'equipment', 'warehouse') and scope_key is not null)),
    constraint management_threshold_status_chk check (status in ('사용', '중지'))
);
create index management_threshold_lookup_idx
    on management_threshold (metric_key, period_from, period_to, scope_kind, scope_key) where status = '사용';

-- @table management_issue | MGT | 규칙으로 감지한 경영 위험 — 근거와 업무 키를 보존한다
create table management_issue (
    id             bigserial primary key,                            -- 내부 키
    issue_key      text not null,                                    -- 같은 원인·대상·기간 중복 방지 키
    metric_key     text references management_metric (metric_key),   -- 근거 지표
    severity       text not null,                                    -- 주의 | 위험
    title          text not null,                                    -- 위험 제목
    observed_value numeric(18,4),                                    -- 최근 관측값
    evidence       jsonb not null default '{}'::jsonb,               -- 근거 수치·업무 키
    source_screen  text not null,                                    -- 출처 화면 ID
    source_query   text not null default '',                         -- 드릴다운 필터 query string
    owner_role     text references sys_role (role_code),             -- 담당 부서
    status         text not null default '신규',                     -- 신규 | 진행 | 해결
    first_seen_at  timestamptz not null default now(),               -- 최초 감지
    last_seen_at   timestamptz not null default now(),               -- 최근 감지
    resolved_at    timestamptz,                                      -- 해결 시각
    close_reason   text,                                             -- 강제 종료 사유
    created_at     timestamptz not null default now(),               -- 등록 일시
    created_by     text,                                             -- 등록자 login_id
    updated_at     timestamptz,                                      -- 수정 일시
    updated_by     text,                                             -- 수정자 login_id
    constraint management_issue_key_uq unique (issue_key),
    constraint management_issue_severity_chk check (severity in ('주의', '위험')),
    constraint management_issue_status_chk check (status in ('신규', '진행', '해결')),
    constraint management_issue_resolved_chk check ((status = '해결') = (resolved_at is not null))
);
create index management_issue_open_idx on management_issue (severity, last_seen_at desc) where status <> '해결';

-- @table management_action | MGT | 위험별 담당 조치 — 담당·기한·상태와 완료자를 남긴다
create table management_action (
    id             bigserial primary key,                            -- 내부 키
    issue_id       bigint not null references management_issue (id), -- 경영 위험
    owner_role     text not null references sys_role (role_code),    -- 담당 부서
    owner_user_id  bigint references sys_user (user_id),             -- 담당자
    due_date       date not null,                                    -- 조치 기한
    action_text    text not null,                                    -- 조치 내용
    status         text not null default '대기',                     -- 대기 | 진행 | 완료 | 취소
    completed_at   timestamptz,                                      -- 완료 시각
    completed_by   bigint references sys_user (user_id),             -- 완료자
    created_at     timestamptz not null default now(),               -- 등록 일시
    created_by     text,                                             -- 등록자 login_id
    updated_at     timestamptz,                                      -- 수정 일시
    updated_by     text,                                             -- 수정자 login_id
    constraint management_action_status_chk check (status in ('대기', '진행', '완료', '취소')),
    constraint management_action_completed_chk check ((status = '완료') = (completed_at is not null))
);
create index management_action_owner_idx on management_action (owner_role, status, due_date);

-- @table financial_import_batch | MGT | ERP 재무자료 업로드 회차 — 같은 기간은 새 회차가 반영되고 이전 회차는 보존한다
create table financial_import_batch (
    id             bigserial primary key,                            -- 내부 키
    period_from    date not null,                                    -- 기준 기간 시작
    period_to      date not null,                                    -- 기준 기간 끝
    round_no       integer not null,                                 -- 같은 기간 회차
    status         text not null default '검증',                     -- 검증 | 반영 | 교체 | 오류
    source_name    text not null,                                    -- 원본 파일명(내용은 저장하지 않음)
    fields         jsonb not null default '[]'::jsonb,               -- 업로드에서 확인된 금액 필드
    row_count      integer not null default 0,                       -- 전체 행 수
    error_count    integer not null default 0,                       -- 오류 행 수
    replaced_by    bigint references financial_import_batch (id),    -- 교체한 새 회차
    applied_at     timestamptz,                                      -- 반영 시각
    created_at     timestamptz not null default now(),               -- 등록 일시
    created_by     text,                                             -- 등록자 login_id
    updated_at     timestamptz,                                      -- 상태 변경 시각
    updated_by     text,                                             -- 변경자 login_id
    constraint financial_import_batch_period_uq unique (period_from, period_to, round_no),
    constraint financial_import_batch_dates_chk check (period_from <= period_to),
    constraint financial_import_batch_status_chk check (status in ('검증', '반영', '교체', '오류')),
    constraint financial_import_batch_counts_chk check (row_count >= 0 and error_count >= 0 and error_count <= row_count)
);
create unique index financial_import_batch_active_uq
    on financial_import_batch (period_from, period_to) where status = '반영';

-- @table financial_fact | MGT | 활성 재무회차의 거래처·품목·월별 수주·출하·원가 사실
create table financial_fact (
    id                bigserial primary key,                         -- 내부 키
    batch_id          bigint not null references financial_import_batch (id), -- 재무 업로드 회차
    row_no            integer not null,                              -- 원본 행 번호
    period_month      date not null,                                 -- 기준 월의 1일
    customer_id       bigint not null references customer (id),      -- MES 거래처
    item_id           bigint not null references item (id),          -- MES 품목
    order_amount      numeric(16,2),                                 -- 수주매출
    shipment_amount   numeric(16,2),                                 -- 출하매출
    standard_cost     numeric(16,2),                                 -- 표준원가
    actual_cost       numeric(16,2),                                 -- 실제원가
    raw               jsonb not null default '{}'::jsonb,            -- 원문 행(파일 자체는 저장하지 않음)
    error             text,                                          -- 오류 사유. 있으면 집계 제외
    created_at        timestamptz not null default now(),             -- 등록 일시
    created_by        text,                                           -- 등록자 login_id
    constraint financial_fact_row_uq unique (batch_id, row_no),
    constraint financial_fact_month_chk check (period_month = date_trunc('month', period_month)::date),
    constraint financial_fact_amount_chk check (
        order_amount is not null or shipment_amount is not null or standard_cost is not null or actual_cost is not null)
);
create index financial_fact_lookup_idx on financial_fact (period_month, customer_id, item_id) where error is null;

-- ════════════════════════════════════════════════════════════════════
-- SYS 시스템 — 권한 · 공통코드 · 로그 · 채번 · AI 호출
-- ════════════════════════════════════════════════════════════════════

-- @table sys_permission | SYS | 권한 칸 — 부서 × 화면 한 칸이 한 행 (W | R). 행이 없으면 권한 없음. 코드가 아니라 데이터다
create table sys_permission (
    role_code   text not null references sys_role (role_code) on delete cascade, -- 부서
    screen_id   text not null,                                       -- 화면 ID (nav.py · 정본 그대로)
    level       text not null,                                       -- W = 처리·조회 | R = 조회
    updated_at  timestamptz,                                         -- 수정 일시
    updated_by  text,                                                -- 수정자 login_id
    constraint sys_permission_pk primary key (role_code, screen_id),
    constraint sys_permission_level_chk check (level in ('W', 'R'))
);

-- @table sys_common_code | SYS | 공통코드 — 설비 · 불량유형 · 수금수단. 참조가 있으면 지우지 않고 사용 중지
create table sys_common_code (
    id          bigserial primary key,                               -- 내부 키
    group_code  text not null,                                       -- 코드 그룹 (설비 · 불량유형 · 수금수단)
    code        text not null,                                       -- 코드 값 (그룹 안에서 중복 금지)
    code_name   text not null,                                       -- 코드 이름
    sort_no     integer not null default 0,                          -- 표시 순서
    note        text,                                                -- 비고
    use_yn      text not null default 'Y',                           -- 사용 여부 Y | N
    created_at  timestamptz not null default now(),                  -- 등록 일시
    created_by  text,                                                -- 등록자 login_id
    updated_at  timestamptz,                                         -- 수정 일시
    updated_by  text,                                                -- 수정자 login_id
    constraint sys_common_code_uq unique (group_code, code),
    constraint sys_common_code_use_chk check (use_yn in ('Y', 'N'))
);

-- @table sys_access_log | SYS | 접근 로그 — 로그인 성공·실패 · 화면 조회 · SSO 진입 · 오류 (G-18)
create table sys_access_log (
    log_id       bigint generated always as identity primary key,    -- 내부 키
    logged_at    timestamptz not null default now(),                 -- 일시 (언제)
    log_type     text not null,                                      -- 구분: 로그인 | 조회 | 변경 | 오류 | SSO
    login_id     text,                                               -- 누가 (실패한 로그인은 입력한 ID)
    role_code    text,                                               -- 그때의 부서
    method       text,                                               -- HTTP 메서드
    path         text,                                               -- 경로
    screen_id    text,                                               -- 화면 ID (nav.py)
    function_id  text,                                               -- 기능 ID (function-list.md)
    target       text,                                               -- 무엇을 (테이블·업무 번호)
    result       text not null,                                      -- 성공 | 실패
    detail       text,                                               -- 내용
    client_ip    text,                                               -- 접속 IP
    constraint sys_access_log_type_chk check (log_type in ('로그인', '조회', '변경', '오류', 'SSO')),
    constraint sys_access_log_result_chk check (result in ('성공', '실패'))
);
create index sys_access_log_at_idx on sys_access_log (logged_at desc);

-- @table sys_change_log | SYS | 데이터 변경 로그 — 쓰기 성공 직후 audit.log_change 가 한 행 (누가 · 언제 · 무엇을)
create table sys_change_log (
    id           bigserial primary key,                              -- 내부 키
    changed_at   timestamptz not null default now(),                 -- 일시
    login_id     text not null,                                      -- 누가
    role_code    text,                                               -- 그때의 부서
    function_id  text not null,                                      -- 기능 ID (function-list.md)
    screen_id    text,                                               -- 화면 ID
    method       text,                                               -- HTTP 메서드
    path         text,                                               -- 경로
    target       text not null,                                      -- 무엇을 (`테이블:업무 번호`)
    detail       text,                                               -- 내용
    client_ip    text                                                -- 접속 IP
);
create index sys_change_log_at_idx on sys_change_log (changed_at desc);

-- @table sys_number_rule | SYS | 채번 형식 — 번호 종류별 한 행 (REQ · WO · MLOT · PLOT · SHP · ERP). 형식은 코드가 아니라 이 행이다 (D-509)
create table sys_number_rule (
    seq_kind     text primary key,                                   -- 번호 종류: REQ | WO | MLOT | PLOT | SHP | ERP
    prefix       text not null default '',                           -- 접두 글자 (예시 — D-509)
    date_format  text not null default '',                           -- 날짜 부분 형식 (to_char 형식 · 빈 글자면 날짜 없음)
    seq_digits   integer not null,                                   -- 일련번호 자릿수
    note         text,                                               -- 비고 (가설 형식의 근거)
    updated_at   timestamptz,                                        -- 수정 일시
    updated_by   text,                                               -- 수정자 login_id
    constraint sys_number_rule_digits_chk check (seq_digits between 1 and 10)
);

-- @table sys_number_seq | SYS | 채번 카운터 — (번호 종류, 범위) 마다 마지막 일련번호
create table sys_number_seq (
    seq_kind    text not null,                                       -- 번호 종류
    seq_scope   text not null default '',                            -- 범위 (날짜 부분 값 · 날짜가 바뀌면 1부터)
    last_value  bigint not null,                                     -- 마지막으로 내준 일련번호
    constraint sys_number_seq_pk primary key (seq_kind, seq_scope)
);

-- ════════════════════════════════════════════════════════════════════
-- DOC 문서관리 — 계정 매핑 · 일회용 SSO 토큰 (D-514)
-- ════════════════════════════════════════════════════════════════════

-- @table doc_account_map | DOC | MES 사용자 ↔ 문서관리 계정 ID (1:1). 매핑이 없으면 SSO 토큰을 발급하지 않는다
create table doc_account_map (
    id          bigserial primary key,                               -- 내부 키
    user_id     bigint not null references sys_user (user_id),       -- MES 사용자
    account_id  text not null,                                       -- 문서관리 계정 ID
    active      boolean not null default true,                       -- 사용 여부 (삭제 대신 false)
    created_at  timestamptz not null default now(),                  -- 등록 일시
    created_by  text,                                                -- 등록자 login_id
    updated_at  timestamptz,                                         -- 수정 일시
    updated_by  text,                                                -- 수정자 login_id
    constraint doc_account_map_user_uq unique (user_id),
    constraint doc_account_map_account_uq unique (account_id)
);

-- @table sso_token | DOC | 일회용 SSO 토큰 — jti · 만료(60초) · 사용 시각. 재사용을 막는다 (D-514)
create table sso_token (
    jti         uuid primary key,                                    -- 토큰 ID
    user_id     bigint not null references sys_user (user_id),       -- 발급받은 사용자
    account_id  text not null,                                       -- 넘긴 문서관리 계정 ID
    issued_at   timestamptz not null default now(),                  -- 발급 시각
    expires_at  timestamptz not null,                                -- 만료 시각 (발급 + 60초)
    used_at     timestamptz,                                         -- 사용 시각 (한 번만 — 있으면 재사용 거부)
    created_at  timestamptz not null default now(),                  -- 등록 일시
    constraint sso_token_expiry_chk check (expires_at > issued_at)
);

-- ════════════════════════════════════════════════════════════════════
-- HOME 내 업무 — 알림 (부서마다 1행 · D-522) · 개인 알림 설정. 할 일은 저장하지 않고 질의로 센다
-- ════════════════════════════════════════════════════════════════════

-- @table notification | HOME | 알림 — 수신 부서마다 1행. (dedupe_key, to_role) 유일. 한 사람이 처리하면 같은 부서에 처리됨 (D-511 · D-522)
create table notification (
    id          bigserial primary key,                               -- 내부 키
    event_key   text not null,                                       -- 이벤트 키 (notify.EVENTS — request_created · … 9종)
    to_role     text not null references sys_role (role_code),       -- 수신 부서
    link        text,                                                -- 눌렀을 때 여는 화면 경로
    dedupe_key  text not null,                                       -- 중복 방지 키 (같은 키 재발생은 무시)
    message     text not null,                                       -- 알림 문장
    handled_at  timestamptz,                                         -- 처리 일시 (부서 안 누구든 처리하면 채운다)
    handled_by  text,                                                -- 처리자 login_id
    created_at  timestamptz not null default now(),                  -- 발생 일시
    constraint notification_dedupe_uq unique (dedupe_key, to_role),
    constraint notification_handled_chk check ((handled_at is null) = (handled_by is null))
);
create index notification_inbox_idx on notification (to_role, handled_at);

-- @table notification_setting | HOME | 개인 추가 알림 설정 — 부서 기본 알림은 끌 수 없다. 메일·메신저는 미확정 (D-518)
create table notification_setting (
    id          bigserial primary key,                               -- 내부 키
    user_id     bigint not null references sys_user (user_id),       -- 사용자
    event_key   text not null,                                       -- 이벤트 키
    enabled     boolean not null default true,                       -- 켜짐 여부
    created_at  timestamptz not null default now(),                  -- 등록 일시
    created_by  text,                                                -- 등록자 login_id
    updated_at  timestamptz,                                         -- 수정 일시
    updated_by  text,                                                -- 수정자 login_id
    constraint notification_setting_uq unique (user_id, event_key)
);

-- ════════════════════════════════════════════════════════════════════
-- 트리거
-- ════════════════════════════════════════════════════════════════════

-- 세션 무효화: 계정의 상태나 비밀번호가 바뀌면 그 계정의 살아 있는 세션을 전부 끊는다. 역할·이름 변경은 올리지 않는다(요청마다 DB 에서 다시 읽는다).
create function sys_user_session_guard() returns trigger
language plpgsql as $$
begin
    if new.role_code is distinct from old.role_code then
        new.permission_overrides := '{}'::jsonb;
    end if;
    if new.status is distinct from old.status or new.password_hash is distinct from old.password_hash then
        new.session_epoch := old.session_epoch + 1;
    end if;
    return new;
end;
$$;

create trigger sys_user_session_epoch_trg
    before update on sys_user
    for each row execute function sys_user_session_guard();

-- 불변 이력: 재고 조정(INV-030 「조정 이력은 수정·삭제하지 않는다」) · 반품·정정(SHP-020 · D-515) 행은 고치거나 지우지 않는다.
create function append_only_guard() returns trigger
language plpgsql as $$
begin
    raise exception '불변 이력입니다 — %.% 행은 % 할 수 없다', tg_table_schema, tg_table_name, tg_op;
end;
$$;

create trigger stock_adjust_append_only_trg
    before update or delete on stock_adjust
    for each row execute function append_only_guard();

create trigger shipment_adjust_append_only_trg
    before update or delete on shipment_adjust
    for each row execute function append_only_guard();

create trigger stock_adjust_no_truncate_trg
    before truncate on stock_adjust
    for each statement execute function append_only_guard();

create trigger shipment_adjust_no_truncate_trg
    before truncate on shipment_adjust
    for each statement execute function append_only_guard();

create trigger management_target_version_append_only_trg
    before update or delete on management_target_version
    for each row execute function append_only_guard();

create trigger management_target_version_no_truncate_trg
    before truncate on management_target_version
    for each statement execute function append_only_guard();

create trigger financial_fact_append_only_trg
    before update or delete on financial_fact
    for each row execute function append_only_guard();

create trigger financial_fact_no_truncate_trg
    before truncate on financial_fact
    for each statement execute function append_only_guard();

-- ════════════════════════════════════════════════════════════════════
-- 뷰 — 저장하지 않고 계산한다 (읽기 전용).
-- 수량 합은 취소 표시된 입고 행을 빼고, 출하는 확정된 출하만 센다.
-- ════════════════════════════════════════════════════════════════════

-- @view v_work_order_status | 지시별 공정 상태 (WO-040) — 지시 수량 · 일보 완료 합 · 제품 입고 합 · 출하 합(확정 출하 · shipment_adjust 반품·정정은 빼지 않는다 — D-515) · 상태
create view v_work_order_status as
select w.id as work_order_id,
       w.work_order_no,
       r.id as request_id,
       r.request_no,
       w.item_id,
       w.qty as order_qty,
       coalesce(d.good_qty, 0) as daily_good_qty,
       coalesce(pr.receipt_qty, 0) as receipt_qty,
       coalesce(s.shipped_qty, 0) as shipped_qty,
       w.status
  from work_order w
  join production_request r on r.id = w.request_id
  left join (select work_order_id, sum(good_qty) as good_qty
               from production_daily group by work_order_id) d on d.work_order_id = w.id
  left join (select work_order_id, sum(qty) as receipt_qty
               from product_receipt where canceled_at is null group by work_order_id) pr on pr.work_order_id = w.id
  left join (select pl.work_order_id, sum(sl.qty) as shipped_qty
               from shipment_line sl
               join shipment_order so on so.id = sl.shipment_order_id and so.status = '확정'
               join product_lot pl on pl.id = sl.product_lot_id
              group by pl.work_order_id) s on s.work_order_id = w.id;
-- @table work_preflight | WO | 작업 준비 및 PPM 검토 이력
create table if not exists work_preflight (
    work_order_id bigint not null references work_order(id) on delete cascade,
    revision integer not null check (revision > 0),
    area text not null check (area in ('design','plate','ppm','start')),
    payload jsonb not null,
    author text not null,
    recorded_at timestamptz not null default now(),
    primary key(work_order_id, revision)
);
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
