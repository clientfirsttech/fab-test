CREATE   PROC [tests].[test.throw]
AS
PRINT N'Check THROW, fail and missing-error sentinel helpers.';
PRINT N'Expect: 4 exceptions caught; NULL message stays NULL.';
SET NOCOUNT ON;

DECLARE @result nvarchar(max), @bytes varbinary(max),
	@proc_id int = OBJECT_ID(N'[tests].[test.throw]');

-- Arrange
--N/A

-- Act
SET @result = test.throw_error(NULL);
SET @bytes = CONVERT(varbinary(max), @result);

-- Assert
EXEC test.assert_null N'NULL error message stays NULL', @bytes;

-- Arrange
--N/A

-- Act
BEGIN TRY
	EXEC test.throw @message = N'Test exception!', @proc_id = @proc_id;
	EXEC test.fail_no_error;
END TRY
BEGIN CATCH
	-- Assert
	EXEC test.assert_error N'Thrown exception metadata', 70000,
		N'Test exception!%<Procedure:> [[]tests].[[]test.throw]%', 1;
END CATCH;

-- Arrange
--N/A

-- Act
BEGIN TRY
	SET @result = test.throw_error(N'basic raw error');
	EXEC test.fail_no_error;
END TRY
BEGIN CATCH
	-- Assert
	EXEC test.assert_error N'Raw error must be raised', 245,
		N'%basic raw error%', DEFAULT;
END CATCH;

-- Arrange
--N/A

-- Act
BEGIN TRY
	SET @result = test.fail(N'basic explicit failure');
	EXEC test.fail_no_error;
END TRY
BEGIN CATCH
	-- Assert
	EXEC test.assert_error N'Explicit failure must be raised', 245,
		N'%Unit-test fail: basic explicit failure%', DEFAULT;
END CATCH;

-- assert_error deliberately rejects the no-error sentinel.
-- Arrange
--N/A

-- Act
BEGIN TRY
	EXEC test.fail_no_error;
	THROW 51091, 'The no-error sentinel did not throw.', 1;
END TRY
BEGIN CATCH
	-- Assert
	IF ERROR_NUMBER() IS DISTINCT FROM 70001 OR ERROR_MESSAGE() NOT LIKE N'Unit-test fail: <<No error>>%'
		THROW;
END CATCH;

GO

