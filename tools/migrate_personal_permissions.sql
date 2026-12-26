alter table sys_user add column if not exists permission_overrides jsonb not null default '{}'::jsonb;
create or replace function sys_user_session_guard() returns trigger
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
