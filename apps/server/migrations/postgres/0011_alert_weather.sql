-- v22: weather warnings keep their event name, sender and end time (null on every other alert).
alter table alerts add column event text collate "C";
alter table alerts add column sender_name text collate "C";
alter table alerts add column expires_at text collate "C";
