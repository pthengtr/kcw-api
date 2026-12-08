-- PARTS9 explorer: allow python_writer to DELETE an unused wrong BCODE from ICMAS.
-- Run on BOTH HQ (KSS) and SYP (kss-pc) as SQL admin.
-- App gate: LINE access_group admin only; requires zero QTYOH2 and no
-- SIDET/PIDET/PODET/ICLOW rows on either site (checked via the reader login).

GRANT SELECT, DELETE ON dbo.ICMAS TO [python_writer];
