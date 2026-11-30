-- v19: which kinds of alerts reach each phone as a push (in-app lists always show everything).
create table notification_prefs (
    account_id text collate "C" not null references accounts (id),
    kind text collate "C" not null,
    push integer not null,
    primary key (account_id, kind)
);
alter table notification_prefs enable row level security;
