CREATE   PROC [test].[get_query_schema]
	@message nvarchar(max),
	@query nvarchar(max),
	@schema_signature nvarchar(max) OUTPUT
AS
BEGIN
	SET NOCOUNT ON;
	DECLARE @whitespace nvarchar(64) = CONCAT(NCHAR(133), NCHAR(160), NCHAR(5760),
			NCHAR(8192), NCHAR(8193), NCHAR(8194), NCHAR(8195), NCHAR(8196), NCHAR(8197),
			NCHAR(8198), NCHAR(8199), NCHAR(8200), NCHAR(8201), NCHAR(8202), NCHAR(8203),
			NCHAR(8232), NCHAR(8233), NCHAR(8239), NCHAR(8287), NCHAR(12288)),
		@whitespace_index int = 0,
		@view_name sysname = N'_query_schema_' + REPLACE(CONVERT(nvarchar(36), NEWID()), N'-', N''),
		@view nvarchar(258), @sql nvarchar(max), @object_id int, @created bit = 0;

	WHILE @whitespace_index <= 32
	BEGIN
		SET @whitespace += NCHAR(@whitespace_index);
		SET @whitespace_index += 1;
	END;
	SET @schema_signature = NULL;
	SET @query = TRIM(@whitespace FROM @query COLLATE Latin1_General_100_BIN2);
	DECLARE @scan_i int = 1, @scan_length int = LEN(@query COLLATE Latin1_General_100_BIN2),
		@scan_state int = 0, @block_depth int = 0, @scan_char int, @scan_next int,
		@first_token int = 1, @last_token int = LEN(@query COLLATE Latin1_General_100_BIN2);
	IF CHARINDEX(N'--', @query COLLATE Latin1_General_100_BIN2) > 0
		OR CHARINDEX(N'/*', @query COLLATE Latin1_General_100_BIN2) > 0
		OR CHARINDEX(NCHAR(39), @query COLLATE Latin1_General_100_BIN2) > 0
		OR CHARINDEX(NCHAR(34), @query COLLATE Latin1_General_100_BIN2) > 0
		OR CHARINDEX(NCHAR(91), @query COLLATE Latin1_General_100_BIN2) > 0
	BEGIN
		SELECT @first_token = 0, @last_token = 0;
		WHILE @scan_i <= @scan_length
		BEGIN
			SET @scan_char = UNICODE(SUBSTRING(@query COLLATE Latin1_General_100_BIN2, @scan_i, 1));
			SET @scan_next = UNICODE(SUBSTRING(@query COLLATE Latin1_General_100_BIN2, @scan_i + 1, 1));
			IF @scan_state = 4
			BEGIN
				IF @scan_char IN (10,13) SET @scan_state = 0;
			END
			ELSE IF @scan_state = 5
			BEGIN
				IF @scan_char = 47 AND @scan_next = 42
				BEGIN SET @block_depth += 1; SET @scan_i += 1; END;
				ELSE IF @scan_char = 42 AND @scan_next = 47
				BEGIN
					SET @block_depth -= 1; SET @scan_i += 1;
					IF @block_depth = 0 SET @scan_state = 0;
				END;
			END
			ELSE IF @scan_state IN (1,2,3)
			BEGIN
				SET @last_token = @scan_i;
				IF (@scan_state = 1 AND @scan_char = 39) OR (@scan_state = 2 AND @scan_char = 34)
					OR (@scan_state = 3 AND @scan_char = 93)
				BEGIN
					IF @scan_next = @scan_char
					BEGIN SET @scan_i += 1; SET @last_token = @scan_i; END;
					ELSE SET @scan_state = 0;
				END;
			END
			ELSE IF @scan_char = 45 AND @scan_next = 45
			BEGIN SET @scan_state = 4; SET @scan_i += 1; END;
			ELSE IF @scan_char = 47 AND @scan_next = 42
			BEGIN SET @scan_state = 5; SET @block_depth = 1; SET @scan_i += 1; END;
			ELSE IF NOT (@scan_char <= 32 OR @scan_char IN
				(133,160,5760,8192,8193,8194,8195,8196,8197,8198,8199,8200,8201,8202,8203,8232,8233,8239,8287,12288))
			BEGIN
				IF @first_token = 0 SET @first_token = @scan_i;
				SET @last_token = @scan_i;
				SET @scan_state = CASE @scan_char WHEN 39 THEN 1 WHEN 34 THEN 2 WHEN 91 THEN 3 ELSE 0 END;
			END;
			SET @scan_i += 1;
		END;
	END;
	IF @scan_state NOT IN (1,2,3)
		AND UNICODE(SUBSTRING(@query COLLATE Latin1_General_100_BIN2, @last_token, 1)) = 59
		SET @query = STUFF(@query COLLATE Latin1_General_100_BIN2, @last_token, 1, N'');
	IF @first_token < @last_token
		AND UNICODE(SUBSTRING(@query COLLATE Latin1_General_100_BIN2, @first_token, 1)) = 59
		SET @query = STUFF(@query COLLATE Latin1_General_100_BIN2, @first_token, 1, N'');
	SET @query = TRIM(@whitespace FROM @query COLLATE Latin1_General_100_BIN2);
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

		IF EXISTS (SELECT 1 FROM sys.sql_expression_dependencies
			WHERE referencing_id = @object_id AND referenced_class = 1
				AND referenced_schema_name IS NULL)
		BEGIN
			SET @message = CONCAT(@message, N': referenced objects must be schema-qualified (for example, dbo.Customer).');
			SET @sql = N'DROP VIEW ' + @view + N';';
			EXEC sys.sp_executesql @sql;
			SET @created = 0;
			EXEC test.assert_not_null @message, NULL;
		END;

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
			BEGIN TRY
				EXEC sys.sp_executesql @sql;
			END TRY
			BEGIN CATCH
				PRINT CONCAT(N'WARNING: schema-probe cleanup failed: ', ERROR_MESSAGE());
			END CATCH;
		END;
		THROW;
	END CATCH;
END;

GO

