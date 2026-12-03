-- v25: weather warnings keep their CAP area polygons (JSON [[[lat, lon], ...], ...]) for the
-- map's Weather layer; null on every other alert.
alter table alerts add column polygons text collate "C";
