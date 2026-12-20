CREATE   PROC [test].[assert_equals_table]
	@message nvarchar(max),
	@expected_table nvarchar(776),
	@actual_table nvarchar(776)
AS
BEGIN
	SET NOCOUNT ON;
	DECLARE @expected_name nvarchar(1035), @actual_name nvarchar(1035),
		@expected_id int, @actual_id int, @expected_temp bit, @actual_temp bit,
		@expected_schema nvarchar(max), @actual_schema nvarchar(max), @schema nvarchar(max),
		@columns nvarchar(max), @projected nvarchar(max), @sql nvarchar(max), @catalog nvarchar(30),
		@object_id int, @unsupported bit, @different bit, @matches bit, @i int = 1, @context nvarchar(max);
	EXEC test.get_table_info @message, @expected_table,
		@expected_name OUTPUT, @expected_id OUTPUT, @expected_temp OUTPUT;
	EXEC test.get_table_info @message, @actual_table,
		@actual_name OUTPUT, @actual_id OUTPUT, @actual_temp OUTPUT;

	WHILE @i <= 2
	BEGIN
		SET @object_id = CASE WHEN @i = 1 THEN @expected_id ELSE @actual_id END;
		SET @catalog = CASE WHEN (@i = 1 AND @expected_temp = 1) OR (@i = 2 AND @actual_temp = 1)
			THEN N'tempdb.sys.columns' ELSE N'sys.columns' END;
		SET @sql = N'SELECT @schema = STRING_AGG(CONVERT(nvarchar(max), QUOTENAME(name)
				+ N'' '' + CONVERT(nvarchar(10), system_type_id)
				+ N'':'' + CONVERT(nvarchar(10), max_length)
				+ N'':'' + CONVERT(nvarchar(10), precision)
				+ N'':'' + CONVERT(nvarchar(10), scale)), N'', '') WITHIN GROUP (ORDER BY column_id),
			@columns = STRING_AGG(CONVERT(nvarchar(max),
				CASE WHEN system_type_id IN (167,175,231,239) THEN N''CONVERT(nvarchar(max), '' + QUOTENAME(name) + N'')''
					WHEN system_type_id = 173 THEN N''CONVERT(varbinary(max), '' + QUOTENAME(name) + N'')''
					ELSE QUOTENAME(name) END
				+ CASE WHEN system_type_id IN (167,175,231,239) THEN N'' COLLATE DATABASE_DEFAULT'' ELSE N'''' END
				+ CASE WHEN system_type_id = 165 THEN N'', DATALENGTH('' + QUOTENAME(name) + N'')''
					WHEN system_type_id = 43 THEN N'', DATEPART(TZOFFSET, '' + QUOTENAME(name) + N'')''
					ELSE N'''' END),
				N'', '') WITHIN GROUP (ORDER BY column_id),
			@unsupported = CONVERT(bit, MAX(CASE WHEN system_type_id IN
				(36,40,41,42,43,48,52,56,58,59,60,61,62,104,106,108,122,127,165,167,173,175,231,239)
				THEN 0 ELSE 1 END))
			FROM ' + @catalog + N' WHERE object_id = @object_id AND is_hidden = 0;';
		EXEC sys.sp_executesql @sql,
			N'@object_id int, @schema nvarchar(max) OUTPUT, @columns nvarchar(max) OUTPUT, @unsupported bit OUTPUT',
			@object_id, @schema OUTPUT, @projected OUTPUT, @unsupported OUTPUT;
		SET @context = CONCAT(@message, N': table comparison requires supported groupable columns.');
		EXEC test.assert_equals @context, 0, @unsupported;
		IF @i = 1
			SELECT @expected_schema = @schema, @columns = @projected;
		ELSE
			SET @actual_schema = @schema;
		SET @i += 1;
	END;

	SET @matches = CASE WHEN @expected_schema IS NOT NULL
		AND CONVERT(varbinary(max), @expected_schema) = CONVERT(varbinary(max), @actual_schema) THEN 1 ELSE 0 END;
	SET @context = CONCAT(@message, N': table column names, order and types must match.');
	EXEC test.assert_equals @context, 1, @matches;

	SET @sql = N'SELECT @different = CASE WHEN EXISTS (
		SELECT ' + @columns + N', COUNT_BIG(*) FROM ' + @expected_name + N' GROUP BY ' + @columns + N'
		EXCEPT
		SELECT ' + @columns + N', COUNT_BIG(*) FROM ' + @actual_name + N' GROUP BY ' + @columns + N'
	) OR EXISTS (
		SELECT ' + @columns + N', COUNT_BIG(*) FROM ' + @actual_name + N' GROUP BY ' + @columns + N'
		EXCEPT
		SELECT ' + @columns + N', COUNT_BIG(*) FROM ' + @expected_name + N' GROUP BY ' + @columns + N'
	) THEN 1 ELSE 0 END;';
	EXEC sys.sp_executesql @sql, N'@different bit OUTPUT', @different = @different OUTPUT;
	SET @message = CONCAT(@message, N': table rows and duplicate counts must match: ', @expected_table, N' / ', @actual_table);
	EXEC test.assert_equals @message, 0, @different;
END;

GO

