CREATE   proc [test].[clear_all_registrations]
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
		then N'#test_vectors' else N'[test].[test_vectors]' end
	, @table_id int = case when @scope = N'session'
		then object_id(N'tempdb..#test_vectors') else object_id(N'[test].[test_vectors]', N'U') end
	, @sql nvarchar(max)

if @table_id is not null begin
	set @sql = N'DELETE FROM ' + @table_name + N';'
	exec sys.sp_executesql @sql
end
set @table_name = case when @scope = N'session'
	then N'#test_dimension_values' else N'[test].[test_dimension_values]' end
set @table_id = case when @scope = N'session'
	then object_id(N'tempdb..#test_dimension_values') else object_id(N'[test].[test_dimension_values]', N'U') end
if @table_id is not null begin
	set @sql = N'DELETE FROM ' + @table_name + N';'
	exec sys.sp_executesql @sql
end

GO

