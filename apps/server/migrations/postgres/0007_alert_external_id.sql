-- v17: the source's own alert id, so a webhook resent after a restart is not sent twice.
-- Older alerts keep null. Read only by the server (RLS stays on, no public policies).
alter table alerts add column external_id text collate "C";
create index alerts_external on alerts (source, external_id);
