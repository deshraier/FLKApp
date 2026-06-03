/*
Demo SQL for portfolio publication.
Merges newly detected errors into the full FLC table by ENP.
*/
SET NOCOUNT ON;

UPDATE full_flk
SET result =
    CASE
        WHEN full_flk.result IN (N'ОК', N'OK', N'') THEN new_errors.result
        ELSE CONCAT(full_flk.result, N', ', new_errors.result)
    END
FROM demo_temp.dbo.full_flk_result AS full_flk
JOIN demo_temp.dbo.flk_result AS new_errors
    ON full_flk.enp = new_errors.enp
WHERE new_errors.result NOT IN (N'ОК', N'OK', N'');

