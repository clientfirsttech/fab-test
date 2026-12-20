CREATE   proc [test].[dimension]
  @test_name nvarchar(max)
, @parameter_name nvarchar(max)
, @values_json nvarchar(max)
as

set nocount on

declare @scope nvarchar(4000) = N'global'
if cast(serverproperty('EngineEdition') as int) <> 11
	exec sys.sp_executesql N'SELECT @scope = CONVERT(nvarchar(4000), SESSION_CONTEXT(N''ttest:vectors:scope''));',
		N'@scope nvarchar(4000) OUTPUT', @scope = @scope output
if @scope is null set @scope = N'global'
if not (
	(@scope collate Latin1_General_100_BIN2 = N'session' and datalength(@scope) = 14)
	or (@scope collate Latin1_General_100_BIN2 = N'global' and datalength(@scope) = 12))
	exec test.throw @message = N'Vector scope must be exactly session or global.';

declare @table_name nvarchar(128) = case when @scope = N'session'
		then N'#test_dimension_values' else N'[test].[test_dimension_values]' end
	, @table_id int = case when @scope = N'session'
		then object_id(N'tempdb..#test_dimension_values') else object_id(N'[test].[test_dimension_values]', N'U') end
	, @sql nvarchar(max)

if @table_id is null begin
	set @sql = concat(N'WARNING: test.dimension skipped in ', @scope, N' scope: ',
		@table_name, N' was not found.')
	print @sql
	print case when @scope = N'session'
		then N'Run CREATE TABLE directly in the calling batch on this connection:'
		else N'Create the permanent table in this database:' end
	set @sql = concat(N'CREATE TABLE ', @table_name, N' (
    procedure_name varchar(2048) COLLATE Latin1_General_100_BIN2_UTF8 NOT NULL,
    parameter_name varchar(512) COLLATE Latin1_General_100_BIN2_UTF8 NOT NULL,
    value varchar(max) COLLATE Latin1_General_100_BIN2_UTF8 NOT NULL
);')
	print @sql
	return
end

declare @canonical_name nvarchar(max), @canonical_parameter nvarchar(128), @inserted int
if parsename(@test_name, 2) is not null
	and parsename(@test_name, 3) is null and parsename(@test_name, 4) is null
	select @canonical_name = test_proc_full_name
	from test.test_procedures
	where object_id(test_proc_full_name) = object_id(@test_name)
		and test_proc_schema_name <> N'test'

if @canonical_name is null
	exec test.throw @message = N'Dimension test must be a schema-qualified discovered test in this database.';
if convert(varbinary(max), @canonical_name) <> convert(varbinary(max),
	convert(nvarchar(max), convert(varchar(max), @canonical_name collate Latin1_General_100_BIN2_UTF8)))
	exec test.throw @message = N'Dimension test name must contain valid Unicode text.';
select @canonical_parameter = name
from sys.parameters
where object_id = object_id(@canonical_name) and parameter_id > 0
	and name collate database_default = @parameter_name collate database_default
if @canonical_parameter is null
	exec test.throw @message = N'Dimension parameter must name a declared test parameter, including @.';
if @values_json is null or isjson(@values_json) <> 1
	or left(ltrim(replace(replace(replace(@values_json, nchar(9), N' '), nchar(10), N' '), nchar(13), N' ')), 1) <> N'['
	exec test.throw @message = N'Dimension values must be a nonempty JSON array.';

-- Invalid/lossy literals fail the same atomic NOT NULL insert; 16 MiB fits Warehouse storage.
set @sql = N'BEGIN TRY
IF EXISTS (SELECT 1 FROM ' + @table_name + N'
	WHERE CONVERT(nvarchar(max), procedure_name) COLLATE Latin1_General_100_BIN2 = @name COLLATE Latin1_General_100_BIN2
		AND CONVERT(nvarchar(max), parameter_name) COLLATE Latin1_General_100_BIN2 = @parameter COLLATE Latin1_General_100_BIN2)
	EXEC test.throw @message = N''Dimension is already registered; reset the selected store before changing it.'';
INSERT ' + @table_name + N' (procedure_name, parameter_name, value)
SELECT CONVERT(varchar(max), @name COLLATE Latin1_General_100_BIN2_UTF8),
	CONVERT(varchar(max), @parameter COLLATE Latin1_General_100_BIN2_UTF8),
	CASE WHEN CHARINDEX(NCHAR(0), literal COLLATE Latin1_General_100_BIN2) > 0
		OR CONVERT(varbinary(max), literal) <> CONVERT(varbinary(max), CONVERT(nvarchar(max), encoded))
		OR DATALENGTH(encoded) > 16777216 THEN NULL ELSE encoded END
FROM OPENJSON(@values_json)
CROSS APPLY (SELECT CASE [type]
		WHEN 0 THEN CAST(N''NULL'' AS nvarchar(max))
		WHEN 1 THEN N''N'' + NCHAR(39)
			-- SQL consumes backslash/newline pairs; insert a continuation to preserve the original pair.
			+ REPLACE(REPLACE(REPLACE(CONVERT(nvarchar(max), [value]) COLLATE Latin1_General_100_BIN2_UTF8,
				NCHAR(39), NCHAR(39) + NCHAR(39)),
				NCHAR(92) + NCHAR(10), NCHAR(92) + NCHAR(92) + NCHAR(10) + NCHAR(10)),
				NCHAR(92) + NCHAR(13), NCHAR(92) + NCHAR(92) + NCHAR(10) + NCHAR(13)) + NCHAR(39)
		WHEN 2 THEN [value]
	END AS literal) AS l
CROSS APPLY (SELECT CONVERT(varchar(max), literal COLLATE Latin1_General_100_BIN2_UTF8) AS encoded) AS e;
SET @inserted = @@ROWCOUNT;
END TRY
BEGIN CATCH
	THROW;
END CATCH;'
exec sys.sp_executesql @sql,
	N'@name nvarchar(max), @parameter nvarchar(128), @values_json nvarchar(max), @inserted int OUTPUT',
	@name = @canonical_name, @parameter = @canonical_parameter, @values_json = @values_json, @inserted = @inserted output
if @inserted = 0
	exec test.throw @message = N'Dimension values cannot be an empty array.';

GO

