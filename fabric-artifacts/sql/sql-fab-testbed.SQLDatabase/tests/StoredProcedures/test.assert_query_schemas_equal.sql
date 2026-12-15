CREATE   PROC [tests].[test.assert_query_schemas_equal]
AS
PRINT N'Compare query schemas, not their returned data.';
PRINT N'Expect: names, order and SQL types must match.';
SET NOCOUNT ON;

DECLARE @expected_query nvarchar(max), @actual_query nvarchar(max), @expected_schema_signature nvarchar(max);

-- Arrange
SET @expected_query = N'SELECT CAST(1 AS int) AS id, CAST(NULL AS varchar(20)) AS name WHERE 1 = 0;';

-- Act
SET @actual_query = N'SELECT CAST(99 AS int) AS id, CAST(''alpha'' AS varchar(20)) AS name;';

-- Assert
EXEC test.assert_query_schemas_equal N'Empty and populated results may have the same schema',
	@expected_query, @actual_query;

-- Arrange
SET @expected_schema_signature = N'[id] int, [amount] decimal(18,2)';

-- Act
SET @actual_query = N';WITH p AS (SELECT CAST(1 AS int) AS id, CAST(10.50 AS decimal(18,2)) AS amount)
	SELECT p.* FROM p;';

-- Assert
EXEC test.assert_schema_signature N'CTE projection matches its explicit schema', @expected_schema_signature, @actual_query;

-- Arrange
SET @expected_query = N'SELECT CAST(1 AS int) AS id, CAST(NULL AS varchar(20)) AS name;';

-- Act
SET @actual_query = N'SELECT CAST(NULL AS varchar(20)) AS name, CAST(1 AS int) AS id;';

-- Assert
BEGIN TRY
	EXEC test.assert_query_schemas_equal N'Column order must differ', @expected_query, @actual_query;
	EXEC test.fail_no_error;
END TRY
BEGIN CATCH
	EXEC test.assert_error N'Column order mismatch fails', 70001, N'%schema%';
END CATCH;

-- Arrange
SET @expected_schema_signature = N'[id] int';

-- Act
SET @actual_query = N'SELECT CAST(1 AS bigint) AS id;';

-- Assert
BEGIN TRY
	EXEC test.assert_schema_signature N'Column type must differ', @expected_schema_signature, @actual_query;
	EXEC test.fail_no_error;
END TRY
BEGIN CATCH
	EXEC test.assert_error N'Column type mismatch fails', 70001, N'%schema%';
END CATCH;

-- Arrange
SET @expected_schema_signature = N'[ID] int';

-- Act
SET @actual_query = N'SELECT CAST(1 AS int) AS id;';

-- Assert
BEGIN TRY
	EXEC test.assert_schema_signature N'Column name case must differ', @expected_schema_signature, @actual_query;
	EXEC test.fail_no_error;
END TRY
BEGIN CATCH
	EXEC test.assert_error N'Case-sensitive column names fail', 70001, N'%schema%';
END CATCH;

GO

