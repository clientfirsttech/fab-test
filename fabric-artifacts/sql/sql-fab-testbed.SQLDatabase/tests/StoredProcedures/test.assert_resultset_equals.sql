CREATE   PROC [tests].[test.assert_resultset_equals]
AS
PRINT N'Compare catalog results and reject different data.';
PRINT N'Expect: values and explicit NULL columns matter.';
SET NOCOUNT ON;

DECLARE @expected_query nvarchar(max), @actual_query nvarchar(max), @caught bit;

-- Arrange
SET @expected_query = N'
		SELECT SCHEMA_NAME(o.schema_id) AS schema_name, o.name AS object_name,
			o.object_id, o.principal_id, o.schema_id, o.parent_object_id,
			o.type, o.type_desc, o.create_date, o.modify_date,
			o.is_ms_shipped, o.is_published, o.is_schema_published
		FROM sys.objects o
		WHERE o.type = N''U'' AND o.is_ms_shipped = 0
		ORDER BY SCHEMA_NAME(o.schema_id) COLLATE Latin1_General_100_BIN2,
			o.name COLLATE Latin1_General_100_BIN2';

-- Act
SET @actual_query = N'
		SELECT SCHEMA_NAME(o.schema_id) AS schema_name, o.name AS object_name,
			o.object_id, o.principal_id, o.schema_id, o.parent_object_id,
			o.type, o.type_desc, o.create_date, o.modify_date,
			o.is_ms_shipped, o.is_published, o.is_schema_published
		FROM sys.tables o
		WHERE o.is_ms_shipped = 0
		ORDER BY SCHEMA_NAME(o.schema_id) COLLATE Latin1_General_100_BIN2,
			o.name COLLATE Latin1_General_100_BIN2';

-- Assert
EXEC test.assert_resultset_equals
	@message = N'sys.objects tables must match sys.tables',
	@expected_query = @expected_query,
	@actual_query = @actual_query;

-- Arrange
SET @expected_query = N'SELECT 1 AS value';
SET @actual_query = N'SELECT 2 AS value';
SET @caught = 0;

-- Act
BEGIN TRY
	EXEC test.assert_resultset_equals N'Different values', @expected_query, @actual_query;
END TRY
BEGIN CATCH
	-- Assert
	IF ERROR_NUMBER() <> 70001 OR ERROR_MESSAGE() NOT LIKE N'%Unit-test fail: Different values%'
		THROW;
	SET @caught = 1;
END CATCH;
IF @caught = 0 THROW 51091, 'Resultset assertion accepted different values.', 1;

-- Arrange
SET @expected_query = N'SELECT 1 AS id, CAST(NULL AS int) AS value';
SET @actual_query = N'SELECT 1 AS id';
SET @caught = 0;

-- Act
BEGIN TRY
	EXEC test.assert_resultset_equals N'NULL is not an absent column', @expected_query, @actual_query;
END TRY
BEGIN CATCH
	-- Assert
	IF ERROR_NUMBER() <> 70001 OR ERROR_MESSAGE() NOT LIKE N'%Unit-test fail: NULL is not an absent column%'
		THROW;
	SET @caught = 1;
END CATCH;
IF @caught = 0 THROW 51091, 'Resultset assertion omitted NULL columns.', 1;

GO

