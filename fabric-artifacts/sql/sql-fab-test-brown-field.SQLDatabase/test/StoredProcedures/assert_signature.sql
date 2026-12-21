CREATE   PROC [test].[assert_signature]
	@message nvarchar(max),
	@expected_schema_signature nvarchar(max),
	@actual_query nvarchar(max)
AS
BEGIN
	SET NOCOUNT ON;
	DECLARE @actual_schema nvarchar(max), @matches bit, @context nvarchar(max),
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
	IF @expected_schema_signature IS NULL OR TRIM(@whitespace FROM @expected_schema_signature COLLATE Latin1_General_100_BIN2) = N''
	BEGIN
		SET @message = CONCAT(@message, N': expected schema must not be NULL or empty.');
		EXEC test.assert_not_null @message, NULL;
		RETURN;
	END;

	SET @context = CONCAT(@message, N': actual query');
	EXEC test.get_query_schema @context, @actual_query, @actual_schema OUTPUT;
	SET @matches = CASE WHEN @actual_schema IS NOT NULL
		AND DATALENGTH(@expected_schema_signature) = DATALENGTH(@actual_schema)
		AND CONVERT(varbinary(max), @expected_schema_signature) = CONVERT(varbinary(max), @actual_schema)
		THEN 1 ELSE 0 END;
	SET @message = CONCAT(@message, N': schema', CHAR(10),
		N'Expected: ', @expected_schema_signature, CHAR(10), N'Actual: ', COALESCE(@actual_schema, N'<missing>'));
	EXEC test.assert_equals @message, 1, @matches;
END;

GO

