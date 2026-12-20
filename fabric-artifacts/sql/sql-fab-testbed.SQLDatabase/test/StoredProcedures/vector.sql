CREATE   proc [test].[vector]
  @test_name nvarchar(max)
, @arguments_sql nvarchar(max)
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

if @table_id is null begin
	set @sql = concat(N'WARNING: test.vector skipped in ', @scope, N' scope: ',
		@table_name, N' was not found.')
	print @sql
	print case when @scope = N'session'
		then N'Run CREATE TABLE directly in the calling batch on this connection:'
		else N'Create the permanent table in this database:' end
	set @sql = concat(N'CREATE TABLE ', @table_name, N' (
    procedure_name varchar(2048) COLLATE Latin1_General_100_BIN2_UTF8 NOT NULL,
    parameters varchar(max) COLLATE Latin1_General_100_BIN2_UTF8 NOT NULL
);')
	print @sql
	return
end

declare @canonical_name nvarchar(max)
if parsename(@test_name, 2) is not null
	and parsename(@test_name, 3) is null and parsename(@test_name, 4) is null
	select @canonical_name = test_proc_full_name
	from test.test_procedures
	where object_id(test_proc_full_name) = object_id(@test_name)
		and test_proc_schema_name <> N'test'

if @canonical_name is null
	exec test.throw @message = N'Vector test must be a schema-qualified discovered test in this database.';
declare @whitespace nvarchar(64) = concat(nchar(133), nchar(160), nchar(5760),
	nchar(8192), nchar(8193), nchar(8194), nchar(8195), nchar(8196), nchar(8197),
	nchar(8198), nchar(8199), nchar(8200), nchar(8201), nchar(8202), nchar(8203),
	nchar(8232), nchar(8233), nchar(8239), nchar(8287), nchar(12288)),
	@whitespace_index int = 0;
-- SQL lexer whitespace includes controls as well as Unicode separators.
while @whitespace_index <= 32
begin
	set @whitespace += nchar(@whitespace_index);
	set @whitespace_index += 1;
end;
if @arguments_sql is null or trim(@whitespace from @arguments_sql collate Latin1_General_100_BIN2) = N''
	exec test.throw @message = N'Vector parameters cannot be NULL or blank.';

if convert(varbinary(max), @canonical_name) <> convert(varbinary(max),
	convert(nvarchar(max), convert(varchar(max), @canonical_name collate Latin1_General_100_BIN2_UTF8)))
	or convert(varbinary(max), @arguments_sql) <> convert(varbinary(max),
		convert(nvarchar(max), convert(varchar(max), @arguments_sql collate Latin1_General_100_BIN2_UTF8)))
	exec test.throw @message = N'Vector test name and parameters must contain valid Unicode text.';

set @sql = N'INSERT ' + @table_name + N' (procedure_name, parameters) VALUES (@name, @arguments_sql);'
exec sys.sp_executesql @sql, N'@name nvarchar(max), @arguments_sql nvarchar(max)',
	@name = @canonical_name, @arguments_sql = @arguments_sql

GO

