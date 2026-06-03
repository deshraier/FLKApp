/*
Demo SQL for portfolio publication.
Shows the general idea of a second-stage correction without production rules.
*/
SET NOCOUNT ON;

DELETE FROM demo_temp.dbo.input_rows;

INSERT INTO demo_temp.dbo.input_rows (
    deystvie, code_dpfs, ser_num_dpfs, enp, fam, im, ot, dr, mesto_dr,
    DOCTP, DOCS_DOCN, DOCDT, DOCORG, SS, LPU, LPUAUTO, LPUTYPE, LPUDT,
    LPUDX, OID, SUBDIV, CODE, SS_DOCTOR, KATEG, SPEC, DT_DOCTOR
)
SELECT
    deystvie, code_dpfs, ser_num_dpfs, enp, fam, im, ot, dr, mesto_dr,
    DOCTP, DOCS_DOCN, DOCDT, DOCORG, SS, LPU, LPUAUTO, LPUTYPE, LPUDT,
    LPUDX, OID, SUBDIV, CODE, SS_DOCTOR, KATEG, SPEC, DT_DOCTOR
FROM demo_temp.dbo.flk_result
WHERE result IN (N'ОК', N'OK');

DELETE FROM demo_temp.dbo.flk_result
WHERE result IN (N'ОК', N'OK');

