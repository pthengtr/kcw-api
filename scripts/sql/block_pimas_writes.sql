-- HQ (KSS) PARTS9 — refuse PIMAS/PIDET writes from legacy Kacc9 (dbo).
--
-- STATUS: install on KSS only. Do not install on SYP (kss-pc): transfer receive
-- still inserts PIMAS/PIDET there for TF bills.
--
-- Allowlist: python_writer only (hq-receive, amend, credit note, transfer on HQ,
-- pay-notes UPDATE). Do NOT exempt sysadmin — Kacc9 on KSS typically uses
-- Windows Administrator / dbo, which is sysadmin and would bypass the block.
--
-- One-off Kacc9 or sqlcmd -E remediations: DISABLE TRIGGER, then ENABLE again:
--   DISABLE TRIGGER dbo.trg_PIMAS_block_writes ON dbo.PIMAS;
--   DISABLE TRIGGER dbo.trg_PIDET_block_writes ON dbo.PIDET;
--   ENABLE TRIGGER dbo.trg_PIMAS_block_writes ON dbo.PIMAS;
--   ENABLE TRIGGER dbo.trg_PIDET_block_writes ON dbo.PIDET;

USE PARTS9;
GO

CREATE OR ALTER TRIGGER dbo.trg_PIMAS_block_writes
ON dbo.PIMAS
AFTER INSERT, UPDATE, DELETE
AS
BEGIN
    SET NOCOUNT ON;
    IF NOT EXISTS (SELECT 1 FROM inserted) AND NOT EXISTS (SELECT 1 FROM deleted)
        RETURN;

    DECLARE @login nvarchar(128) = ORIGINAL_LOGIN();
    IF @login IS NULL OR @login = N''
        SET @login = SUSER_SNAME();

    IF @login = N'python_writer'
        RETURN;

    -- NCHAR keeps the message intact when sqlcmd is not on UTF-8.
    -- "ห้ามแก้ไขบิลซื้อใน PARTS9 แล้ว ใช้ระบบรับสินค้าเข้า HQ"
    DECLARE @msg nvarchar(200) =
        NCHAR(3627)+NCHAR(3657)+NCHAR(3634)+NCHAR(3617)+NCHAR(3649)+NCHAR(3585)+NCHAR(3657)+NCHAR(3652)+NCHAR(3586)+
        NCHAR(3610)+NCHAR(3636)+NCHAR(3621)+NCHAR(3594)+NCHAR(3639)+NCHAR(3657)+NCHAR(3629)+NCHAR(3651)+NCHAR(3609)+
        NCHAR(32)+NCHAR(80)+NCHAR(65)+NCHAR(82)+NCHAR(84)+NCHAR(83)+NCHAR(57)+NCHAR(32)+NCHAR(3649)+NCHAR(3621)+
        NCHAR(3657)+NCHAR(3623)+NCHAR(32)+NCHAR(3651)+NCHAR(3594)+NCHAR(3657)+NCHAR(3619)+NCHAR(3632)+NCHAR(3610)+
        NCHAR(3610)+NCHAR(3626)+NCHAR(3633)+NCHAR(3656)+NCHAR(3591)+NCHAR(3595)+NCHAR(3639)+NCHAR(3657)+NCHAR(3629)+
        NCHAR(3648)+NCHAR(3626)+NCHAR(3657)+NCHAR(3634)+NCHAR(32)+NCHAR(72)+NCHAR(81);
    ROLLBACK TRANSACTION;
    THROW 51001, @msg, 1;
END
GO

CREATE OR ALTER TRIGGER dbo.trg_PIDET_block_writes
ON dbo.PIDET
AFTER INSERT, UPDATE, DELETE
AS
BEGIN
    SET NOCOUNT ON;
    IF NOT EXISTS (SELECT 1 FROM inserted) AND NOT EXISTS (SELECT 1 FROM deleted)
        RETURN;

    DECLARE @login nvarchar(128) = ORIGINAL_LOGIN();
    IF @login IS NULL OR @login = N''
        SET @login = SUSER_SNAME();

    IF @login = N'python_writer'
        RETURN;

    DECLARE @msg nvarchar(200) =
        NCHAR(3627)+NCHAR(3657)+NCHAR(3634)+NCHAR(3617)+NCHAR(3649)+NCHAR(3585)+NCHAR(3657)+NCHAR(3652)+NCHAR(3586)+
        NCHAR(3610)+NCHAR(3636)+NCHAR(3621)+NCHAR(3594)+NCHAR(3639)+NCHAR(3657)+NCHAR(3629)+NCHAR(3651)+NCHAR(3609)+
        NCHAR(32)+NCHAR(80)+NCHAR(65)+NCHAR(82)+NCHAR(84)+NCHAR(83)+NCHAR(57)+NCHAR(32)+NCHAR(3649)+NCHAR(3621)+
        NCHAR(3657)+NCHAR(3623)+NCHAR(32)+NCHAR(3651)+NCHAR(3594)+NCHAR(3657)+NCHAR(3619)+NCHAR(3632)+NCHAR(3610)+
        NCHAR(3610)+NCHAR(3626)+NCHAR(3633)+NCHAR(3656)+NCHAR(3591)+NCHAR(3595)+NCHAR(3639)+NCHAR(3657)+NCHAR(3629)+
        NCHAR(3648)+NCHAR(3626)+NCHAR(3657)+NCHAR(3634)+NCHAR(32)+NCHAR(72)+NCHAR(81);
    ROLLBACK TRANSACTION;
    THROW 51001, @msg, 1;
END
GO
