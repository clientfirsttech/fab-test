CREATE   PROC [tests].[test.assert_null]
AS
PRINT N'Check NULLs, empty scalar SELECTs and empty aggregates.';
PRINT N'Expect: NULLs pass; empty bytes and zero are rejected.';
SET NOCOUNT ON;

DECLARE @empty_value nvarchar(128), @empty_sum int, @empty_count int,
	@bytes varbinary(max);

-- Arrange
SET @empty_value = (SELECT name FROM sys.tables WHERE 1 = 0);
SELECT @empty_sum = SUM(v.value), @empty_count = COUNT(*)
FROM (VALUES (1)) v(value)
WHERE 1 = 0;

-- Act
EXEC test.assert_null N'Literal NULL', NULL;
SET @bytes = CONVERT(varbinary(max), NULLIF(1, 1));
EXEC test.assert_null N'NULLIF returns NULL', @bytes;
SET @bytes = CONVERT(varbinary(max), @empty_value);
EXEC test.assert_null N'Empty scalar SELECT returns NULL', @bytes;
SET @bytes = CONVERT(varbinary(max), @empty_sum);
EXEC test.assert_null N'SUM of an empty set is NULL', @bytes;

-- Assert
IF test.is_null(NULL) IS DISTINCT FROM 1
	OR test.is_null(0x) IS DISTINCT FROM 0
	OR test.is_null(0x00) IS DISTINCT FROM 0
	THROW 51091, 'NULL predicate returned an incorrect result.', 1;

-- Arrange
--N/A

-- Act
BEGIN TRY
	EXEC test.assert_null N'basic non-NULL rejection', 0x;
	EXEC test.fail_no_error;
END TRY
BEGIN CATCH
	-- Assert
	EXEC test.assert_error N'Empty bytes are not NULL', 70001,
		N'%Unit-test fail: basic non-NULL rejection%', DEFAULT;
	RAISERROR('[CAUGHT EXPECTED EXCEPTION] non-NULL bytes rejected.', 0, 1) WITH NOWAIT;
END CATCH;

BEGIN TRY
	-- Arrange
	SET @bytes = CONVERT(varbinary(max), @empty_count);

	-- Act
	EXEC test.assert_null N'COUNT of an empty set is zero', @bytes;
	EXEC test.fail_no_error;
END TRY
BEGIN CATCH
	-- Assert
	EXEC test.assert_error N'Zero is not NULL', 70001,
		N'%Unit-test fail: COUNT of an empty set is zero%', DEFAULT;
	RAISERROR('[CAUGHT EXPECTED EXCEPTION] zero rejected.', 0, 1) WITH NOWAIT;
END CATCH;

GO

