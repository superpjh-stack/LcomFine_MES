begin;

alter table material_receipt
    add column if not exists receipt_kind text not null default 'raw'
    constraint material_receipt_kind_chk check (receipt_kind in ('raw', 'auxiliary', 'consumables', 'outsourcing'));

alter table material_lot
    add column if not exists unit_price numeric(14,3)
    constraint material_lot_unit_price_chk check (unit_price >= 0);

commit;
