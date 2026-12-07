CREATE   PROC [test].[assert_empty_table]
	@message nvarchar(max),
	@table_name nvarchar(776)
AS
BEGIN
	SET NOCOUNT ON;
	DECLARE @name nvarchar(1035), @object_id int, @is_temp bit, @has_rows bit, @sql nvarchar(max);
	EXEC test.get_table_info @message, @table_name, @name OUTPUT, @object_id OUTPUT, @is_temp OUTPUT;
	SET @sql = N'SELECT @has_rows = CASE WHEN EXISTS (SELECT 1 FROM ' + @name + N') THEN 1 ELSE 0 END;';
	EXEC sys.sp_executesql @sql, N'@has_rows bit OUTPUT', @has_rows = @has_rows OUTPUT;
	SET @message = CONCAT(@message, N': table must be empty: ', @table_name);
	EXEC test.assert_equals @message, 0, @has_rows;
END;

GO

