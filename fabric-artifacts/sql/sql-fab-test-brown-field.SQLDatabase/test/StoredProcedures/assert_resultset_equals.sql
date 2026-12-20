CREATE   PROC [test].[assert_resultset_equals]
	@message nvarchar(max),
	@expected_query nvarchar(max),
	@actual_query nvarchar(max)
AS
BEGIN
	SET NOCOUNT ON;
	IF CAST(SERVERPROPERTY('EngineEdition') AS int) = 11
	BEGIN
		EXEC test.throw @message = N'assert_resultset_equals uses SQL Server scalar FOR JSON capture. On Fabric Warehouse compare persistent tables/views with assert_equals_table and, when needed, assert_schema_equals.' ;
		RETURN;
	END;

	DECLARE @expected nvarchar(max), @actual nvarchar(max), @sql nvarchar(max),
		@whitespace nvarchar(64) = CONCAT(NCHAR(133), NCHAR(160), NCHAR(5760),
			NCHAR(8192), NCHAR(8193), NCHAR(8194), NCHAR(8195), NCHAR(8196), NCHAR(8197),
			NCHAR(8198), NCHAR(8199), NCHAR(8200), NCHAR(8201), NCHAR(8202), NCHAR(8203),
			NCHAR(8232), NCHAR(8233), NCHAR(8239), NCHAR(8287), NCHAR(12288)),
		@whitespace_index int = 0;
	WHILE @whitespace_index <= 32
	BEGIN
		SET @whitespace += NCHAR(@whitespace_index);
		SET @whitespace_index += 1;
	END;

	DECLARE @input_number int = 0, @clean_query nvarchar(max), @scan_i int, @scan_length int,
		@scan_state int, @block_depth int, @scan_char int, @scan_next int, @last_token int;
	WHILE @input_number < 2
	BEGIN
		SET @clean_query = TRIM(@whitespace FROM
			CASE @input_number WHEN 0 THEN @expected_query ELSE @actual_query END COLLATE Latin1_General_100_BIN2);
		SET @last_token = LEN(@clean_query COLLATE Latin1_General_100_BIN2);
		SET @scan_state = 0;
		IF CHARINDEX(N'--', @clean_query COLLATE Latin1_General_100_BIN2) > 0
			OR CHARINDEX(N'/*', @clean_query COLLATE Latin1_General_100_BIN2) > 0
			OR CHARINDEX(NCHAR(39), @clean_query COLLATE Latin1_General_100_BIN2) > 0
			OR CHARINDEX(NCHAR(34), @clean_query COLLATE Latin1_General_100_BIN2) > 0
			OR CHARINDEX(NCHAR(91), @clean_query COLLATE Latin1_General_100_BIN2) > 0
		BEGIN
			SELECT @scan_i = 1, @scan_length = @last_token, @last_token = 0, @scan_state = 0, @block_depth = 0;
			WHILE @scan_i <= @scan_length
			BEGIN
				SET @scan_char = UNICODE(SUBSTRING(@clean_query COLLATE Latin1_General_100_BIN2, @scan_i, 1));
				SET @scan_next = UNICODE(SUBSTRING(@clean_query COLLATE Latin1_General_100_BIN2, @scan_i + 1, 1));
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
					SET @last_token = @scan_i;
					SET @scan_state = CASE @scan_char WHEN 39 THEN 1 WHEN 34 THEN 2 WHEN 91 THEN 3 ELSE 0 END;
				END;
				SET @scan_i += 1;
			END;
		END;
		IF @scan_state NOT IN (1,2,3)
			AND UNICODE(SUBSTRING(@clean_query COLLATE Latin1_General_100_BIN2, @last_token, 1)) = 59
			SET @clean_query = STUFF(@clean_query COLLATE Latin1_General_100_BIN2, @last_token, 1, N'');
		SET @clean_query = TRIM(@whitespace FROM @clean_query COLLATE Latin1_General_100_BIN2);
		IF @input_number = 0 SET @expected_query = @clean_query;
		ELSE SET @actual_query = @clean_query;
		SET @input_number += 1;
	END;

	IF @expected_query IS NULL OR @expected_query = N''
	BEGIN
		SET @message = CONCAT(@message, N': expected query must not be NULL or empty.');
		EXEC test.assert_not_null @message, NULL;
		RETURN;
	END;
	IF @actual_query IS NULL OR @actual_query = N''
	BEGIN
		SET @message = CONCAT(@message, N': actual query must not be NULL or empty.');
		EXEC test.assert_not_null @message, NULL;
		RETURN;
	END;

	SET @sql = N'SET @json = (' + NCHAR(10) + @expected_query
		+ NCHAR(10) + N'FOR JSON PATH, INCLUDE_NULL_VALUES);';
	EXEC sys.sp_executesql @sql, N'@json nvarchar(max) OUTPUT', @json = @expected OUTPUT;

	SET @sql = N'SET @json = (' + NCHAR(10) + @actual_query
		+ NCHAR(10) + N'FOR JSON PATH, INCLUDE_NULL_VALUES);';
	EXEC sys.sp_executesql @sql, N'@json nvarchar(max) OUTPUT', @json = @actual OUTPUT;

	SELECT @expected = COALESCE(@expected, N'[]'), @actual = COALESCE(@actual, N'[]');
	IF test.is_json_equal(@expected, @actual) <> 1
	BEGIN
		DECLARE @expected_preview nvarchar(max) = CASE WHEN DATALENGTH(@expected) <= 1200 THEN @expected
			ELSE LEFT(@expected COLLATE Latin1_General_100_CI_AS_SC, 150) + N'...'
				+ RIGHT(@expected COLLATE Latin1_General_100_CI_AS_SC, 150) END,
			@actual_preview nvarchar(max) = CASE WHEN DATALENGTH(@actual) <= 1200 THEN @actual
			ELSE LEFT(@actual COLLATE Latin1_General_100_CI_AS_SC, 150) + N'...'
				+ RIGHT(@actual COLLATE Latin1_General_100_CI_AS_SC, 150) END;
		SET @message = CONCAT(N'Unit-test fail: ', LEFT(@message COLLATE Latin1_General_100_CI_AS_SC, 200), CHAR(13), CHAR(10),
			N'expected: <', @expected_preview, N'> (bytes ', DATALENGTH(@expected), N')', CHAR(13), CHAR(10),
			N'but was : <', @actual_preview, N'> (bytes ', DATALENGTH(@actual), N')');
		EXEC test.throw @message = @message, @error_number = 70001;
	END;
END;

GO

