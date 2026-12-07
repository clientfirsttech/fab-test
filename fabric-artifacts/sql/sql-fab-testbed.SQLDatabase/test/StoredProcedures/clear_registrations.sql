CREATE   proc [test].[clear_registrations]
  @test_name nvarchar(max)
as

set nocount on

if @test_name is null
	exec test.throw @message = N'Test name is required. Use test.clear_all_registrations for an all-tests reset.';

declare @scope nvarchar(4000) = N'global'
if cast(serverproperty('EngineEdition') as int) <> 11
	exec sys.sp_executesql N'SELECT @scope = CONVERT(nvarchar(4000), SESSION_CONTEXT(N''ttest:vectors:scope''));',
		N'@scope nvarchar(4000) OUTPUT', @scope = @scope output
if @scope is null set @scope = N'global'
if not (
	(@scope collate Latin1_General_100_BIN2 = N'session' and datalength(@scope) = 14)
	or (@scope collate Latin1_General_100_BIN2 = N'global' and datalength(@scope) = 12))
	exec test.throw @message = N'Vector scope must be exactly session or global.';

declare @canonical_name nvarchar(max)
if parsename(@test_name, 2) is not null
	and parsename(@test_name, 3) is null and parsename(@test_name, 4) is null
	select @canonical_name = test_proc_full_name
	from test.test_procedures
	where object_id(test_proc_full_name) = object_id(@test_name)
		and test_proc_schema_name <> N'test'
if @canonical_name is null
	exec test.throw @message = N'Reset test must be a schema-qualified discovered test in this database.';

declare @table_name nvarchar(128) = case when @scope = N'session'
		then N'#test_vectors' else N'[test].[test_vectors]' end
	, @table_id int = case when @scope = N'session'
		then object_id(N'tempdb..#test_vectors') else object_id(N'[test].[test_vectors]', N'U') end
	, @sql nvarchar(max)

if @table_id is not null begin
	set @sql = N'DELETE FROM ' + @table_name + N'
		WHERE CONVERT(nvarchar(max), procedure_name) COLLATE Latin1_General_100_BIN2 = @name COLLATE Latin1_General_100_BIN2;'
	exec sys.sp_executesql @sql, N'@name nvarchar(max)', @name = @canonical_name
end

set @table_name = case when @scope = N'session'
	then N'#test_dimension_values' else N'[test].[test_dimension_values]' end
set @table_id = case when @scope = N'session'
	then object_id(N'tempdb..#test_dimension_values') else object_id(N'[test].[test_dimension_values]', N'U') end
if @table_id is not null begin
	set @sql = N'DELETE FROM ' + @table_name + N'
		WHERE CONVERT(nvarchar(max), procedure_name) COLLATE Latin1_General_100_BIN2 = @name COLLATE Latin1_General_100_BIN2;'
	exec sys.sp_executesql @sql, N'@name nvarchar(max)', @name = @canonical_name
end

GO

