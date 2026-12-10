-- Expose receipt_cancel to PostgREST / service_role after create.

grant all on table receive_note.receipt_cancel to anon, authenticated, service_role;

notify pgrst, 'reload schema';
