CREATE   PROC [test].[assert_schema_signature]
	@message nvarchar(max),
	@expected_schema_signature nvarchar(max),
	@actual_query nvarchar(max)
AS
BEGIN
	SET NOCOUNT ON;
	DECLARE @actual_schema nvarchar(max), @matches bit, @context nvarchar(max),
		@whitespace nvarchar(4) = N' ' + NCHAR(9) + NCHAR(10) + NCHAR(13);
	IF @expected_schema_signature IS NULL OR TRIM(@whitespace FROM @expected_schema_signature) = N''
	BEGIN
		SET @message = CONCAT(@message, N': expected schema must not be NULL or empty.');
		EXEC test.assert_not_null @message, NULL;
		RETURN;
	END;

	SET @context = CONCAT(@message, N': actual query');
	EXEC test.get_query_schema @context, @actual_query, @actual_schema OUTPUT;
	SET @matches = CASE WHEN @actual_schema IS NOT NULL
		AND CONVERT(varbinary(max), @expected_schema_signature) = CONVERT(varbinary(max), @actual_schema)
		THEN 1 ELSE 0 END;
	SET @message = CONCAT(@message, N': schema', CHAR(10),
		N'Expected: ', @expected_schema_signature, CHAR(10), N'Actual: ', COALESCE(@actual_schema, N'<missing>'));
	EXEC test.assert_equals @message, 1, @matches;
END;

GO

