alter table work_preflight drop constraint if exists work_preflight_area_check,
    add constraint work_preflight_area_check check (area in ('design','plate','ppm','start'));
