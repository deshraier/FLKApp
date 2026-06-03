/*
Demo SQL for portfolio publication.
This file is intentionally simplified and anonymized.
It does not contain production database names, real tables, real reference data, or real identifiers.
*/
SET NOCOUNT ON;

DECLARE @MPI INT;
SET @MPI = ?;

DELETE FROM demo_temp.dbo.flk_result;

INSERT INTO demo_temp.dbo.flk_result (
    deystvie, code_dpfs, ser_num_dpfs, enp, fam, im, ot, dr, mesto_dr,
    DOCTP, DOCS_DOCN, DOCDT, DOCORG, SS, LPU, LPUAUTO, LPUTYPE, LPUDT,
    LPUDX, OID, SUBDIV, CODE, SS_DOCTOR, KATEG, SPEC, DT_DOCTOR, result
)
SELECT
    deystvie, code_dpfs, ser_num_dpfs, enp, fam, im, ot, dr, mesto_dr,
    DOCTP, DOCS_DOCN, DOCDT, DOCORG, SS, LPU, LPUAUTO, LPUTYPE, LPUDT,
    LPUDX, OID, SUBDIV, CODE, SS_DOCTOR, KATEG, SPEC, DT_DOCTOR,
    CASE
        WHEN NULLIF(LTRIM(RTRIM(enp)), '') IS NULL THEN N'ENP is required'
        WHEN NULLIF(LTRIM(RTRIM(fam)), '') IS NULL THEN N'Last name is required'
        WHEN NULLIF(LTRIM(RTRIM(LPU)), '') IS NULL THEN N'Medical organization code is required'
        ELSE N'ОК'
    END AS result
FROM demo_temp.dbo.input_rows;

