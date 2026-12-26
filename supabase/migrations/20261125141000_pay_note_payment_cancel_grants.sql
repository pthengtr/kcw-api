-- Append-only audit: only the pay-notes service (service_role) may add / read rows.
-- Revoke first: default privileges in schema pay_note grant ALL to these roles.

revoke all on table pay_note.payment_cancel from public, anon, authenticated, service_role;
grant select, insert on table pay_note.payment_cancel to service_role;

notify pgrst, 'reload schema';
