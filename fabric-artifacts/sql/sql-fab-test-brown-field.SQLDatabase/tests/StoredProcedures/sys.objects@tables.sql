CREATE   PROC [tests].[sys.objects@tables]
AS
PRINT N'Compare sys.objects user tables with sys.tables.';
PRINT N'Expect: all common columns match, including NULLs.';
SET NOCOUNT ON;

DECLARE @expected nvarchar(max), @actual nvarchar(max);

-- Arrange
SELECT @expected = CONCAT(N'[', STRING_AGG(CONVERT(nvarchar(max), JSON_OBJECT(
		'schema_name': SCHEMA_NAME(o.schema_id), 'object_name': o.name,
		'object_id': o.object_id, 'principal_id': o.principal_id, 'schema_id': o.schema_id,
		'parent_object_id': o.parent_object_id, 'type': o.type, 'type_desc': o.type_desc,
		'create_date': o.create_date, 'modify_date': o.modify_date,
		'is_ms_shipped': o.is_ms_shipped, 'is_published': o.is_published,
		'is_schema_published': o.is_schema_published)), N',')
		WITHIN GROUP (ORDER BY SCHEMA_NAME(o.schema_id) COLLATE Latin1_General_100_BIN2,
			o.name COLLATE Latin1_General_100_BIN2), N']')
	FROM sys.objects o
	WHERE o.type = N'U' AND o.is_ms_shipped = 0;

-- Act
SELECT @actual = CONCAT(N'[', STRING_AGG(CONVERT(nvarchar(max), JSON_OBJECT(
		'schema_name': SCHEMA_NAME(o.schema_id), 'object_name': o.name,
		'object_id': o.object_id, 'principal_id': o.principal_id, 'schema_id': o.schema_id,
		'parent_object_id': o.parent_object_id, 'type': o.type, 'type_desc': o.type_desc,
		'create_date': o.create_date, 'modify_date': o.modify_date,
		'is_ms_shipped': o.is_ms_shipped, 'is_published': o.is_published,
		'is_schema_published': o.is_schema_published)), N',')
		WITHIN GROUP (ORDER BY SCHEMA_NAME(o.schema_id) COLLATE Latin1_General_100_BIN2,
			o.name COLLATE Latin1_General_100_BIN2), N']')
	FROM sys.tables o
	WHERE o.is_ms_shipped = 0;

-- Assert
EXEC test.assert_equals N'sys.objects tables must match sys.tables', @expected, @actual;

GO

