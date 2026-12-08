CREATE   PROC [tests].[test.assert_not_null]
AS
PRINT N'Check non-NULL bytes, empty bytes and NULL.';
PRINT N'Expect: both byte values pass; NULL failure is caught.';
SET NOCOUNT ON;

-- Arrange
--N/A

-- Act
EXEC test.assert_not_null N'Non-NULL bytes', 0x01;
EXEC test.assert_not_null N'Empty bytes are not NULL', 0x;

-- Assert
IF test.is_not_null(NULL) IS DISTINCT FROM 0
	OR test.is_not_null(0x) IS DISTINCT FROM 1
	OR test.is_not_null(0x01) IS DISTINCT FROM 1
	THROW 51091, 'Non-NULL predicate returned an incorrect result.', 1;

-- Arrange
--N/A

-- Act
BEGIN TRY
	EXEC test.assert_not_null N'basic NULL rejection', NULL;
	EXEC test.fail_no_error;
END TRY
BEGIN CATCH
	-- Assert
	EXEC test.assert_error N'NULL must be rejected', 70001,
		N'%Unit-test fail: basic NULL rejection%', DEFAULT;
	RAISERROR('[CAUGHT EXPECTED EXCEPTION] NULL rejected.', 0, 1) WITH NOWAIT;
END CATCH;

GO

