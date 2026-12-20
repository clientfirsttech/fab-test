CREATE   PROC [test].[assert_error]
	@message nvarchar(max),
	@expected_number int = NULL,
	@expected_message_pattern nvarchar(max) = NULL,
	@expected_state int = NULL
AS
BEGIN
	SET NOCOUNT ON;
	DECLARE @actual_number int = ERROR_NUMBER(), @actual_message nvarchar(max) = ERROR_MESSAGE(),
		@actual_state int = ERROR_STATE(), @failure nvarchar(max);

	IF DATALENGTH(@expected_message_pattern) > 8000
		SET @failure = CONCAT(LEFT(@message COLLATE Latin1_General_100_CI_AS_KS_WS_SC_UTF8, 200),
			N': error message LIKE pattern must not exceed 8000 bytes.');
	ELSE IF @actual_number IS NULL OR (@actual_number = 70001 AND @actual_state = 1
		AND (CONVERT(varbinary(max), @actual_message)
			= CONVERT(varbinary(max), N'Unit-test fail: <<No error>>')
			OR SUBSTRING(CONVERT(varbinary(max), @actual_message), 1,
				DATALENGTH(N'Unit-test fail: <<No error>>: '))
				= CONVERT(varbinary(max), N'Unit-test fail: <<No error>>: ')))
		SET @failure = CONCAT(@message, N'. Expected a caught error; none was caught.',
			CASE WHEN DATALENGTH(@actual_message) > DATALENGTH(N'Unit-test fail: <<No error>>')
				THEN CONCAT(N' ', @actual_message) ELSE N'' END);
	ELSE IF (@expected_number IS NOT NULL AND @actual_number IS DISTINCT FROM @expected_number)
		OR (@expected_message_pattern IS NOT NULL
			AND (@actual_message IS NULL OR @actual_message NOT LIKE @expected_message_pattern))
		OR (@expected_state IS NOT NULL AND @actual_state IS DISTINCT FROM @expected_state)
		SET @failure = CONCAT(@message,
			N'. Expected error number: ', COALESCE(CONVERT(nvarchar(12), @expected_number), N'<any>'),
			N'; message pattern: ', COALESCE(N'<' + @expected_message_pattern + N'>', N'<any>'),
			N'; state: ', COALESCE(CONVERT(nvarchar(12), @expected_state), N'<any>'),
			N'. Got error number: ', @actual_number,
			N'; message: <', @actual_message, N'>; state: ', @actual_state, N'.');

	IF @failure IS NOT NULL
	BEGIN
		SET @failure = CONCAT(N'Unit-test fail: ', @failure);
		EXEC test.throw @message = @failure, @error_number = 70001;
	END;
END;

GO

