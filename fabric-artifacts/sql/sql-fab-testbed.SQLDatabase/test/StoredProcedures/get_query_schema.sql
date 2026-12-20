CREATE   PROC [test].[get_query_schema]
	@message nvarchar(max),
	@query nvarchar(max),
	@schema_signature nvarchar(max) OUTPUT
AS
BEGIN
	SET NOCOUNT ON;
	DECLARE @whitespace nvarchar(4) = N' ' + NCHAR(9) + NCHAR(10) + NCHAR(13),
		@view_name sysname = N'_query_schema_' + REPLACE(CONVERT(nvarchar(36), NEWID()), N'-', N''),
		@view nvarchar(258), @sql nvarchar(max), @object_id int, @created bit = 0;

	SET @schema_signature = NULL;
	SET @query = TRIM(@whitespace FROM @query);
	IF LEFT(@query, 1) = N';'
		SET @query = TRIM(@whitespace FROM SUBSTRING(@query, 2, LEN(@query)));
	IF RIGHT(@query, 1) = N';'
		SET @query = TRIM(@whitespace FROM LEFT(@query, LEN(@query) - 1));
	IF @query IS NULL OR @query = N''
	BEGIN
		SET @message = CONCAT(@message, N': query must not be NULL or empty.');
		EXEC test.assert_not_null @message, NULL;
		RETURN;
	END;

	SET @view = N'[test].' + QUOTENAME(@view_name);
	IF OBJECT_ID(@view) IS NOT NULL
		THROW 51090, 'Schema probe name already exists; it was not overwritten.', 1;
	BEGIN TRY
		SET @sql = N'CREATE VIEW ' + @view + N' AS ' + NCHAR(10) + @query + NCHAR(10) + N';';
		EXEC sys.sp_executesql @sql;
		SET @created = 1;
		SET @object_id = OBJECT_ID(@view);

		SELECT @schema_signature = STRING_AGG(CONVERT(nvarchar(max), QUOTENAME(c.name) + N' ' + t.name
			+ CASE
				WHEN t.name IN (N'varchar', N'char', N'varbinary', N'binary')
					THEN N'(' + CASE WHEN c.max_length = -1 THEN N'max'
						ELSE CONVERT(nvarchar(10), c.max_length) END + N')'
				WHEN t.name IN (N'nvarchar', N'nchar')
					THEN N'(' + CASE WHEN c.max_length = -1 THEN N'max'
						ELSE CONVERT(nvarchar(10), c.max_length / 2) END + N')'
				WHEN t.name IN (N'decimal', N'numeric')
					THEN N'(' + CONVERT(nvarchar(10), c.precision) + N','
						+ CONVERT(nvarchar(10), c.scale) + N')'
				WHEN t.name IN (N'datetime2', N'datetimeoffset', N'time')
					THEN N'(' + CONVERT(nvarchar(10), c.scale) + N')'
				ELSE N'' END), N', ') WITHIN GROUP (ORDER BY c.column_id)
		FROM sys.columns c
		JOIN sys.types t ON t.user_type_id =
			CASE WHEN c.system_type_id = 240 THEN c.user_type_id ELSE c.system_type_id END
		WHERE c.object_id = @object_id;

		SET @sql = N'DROP VIEW ' + @view + N';';
		EXEC sys.sp_executesql @sql;
	END TRY
	BEGIN CATCH
		IF @created = 1
		BEGIN
			SET @sql = N'DROP VIEW IF EXISTS ' + @view + N';';
			EXEC sys.sp_executesql @sql;
		END;
		THROW;
	END CATCH;
END;

GO

