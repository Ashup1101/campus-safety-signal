-- v19: what people choose notifications by (emergency | weather | drill). Older alerts keep null.
alter table alerts add column category text collate "C";
