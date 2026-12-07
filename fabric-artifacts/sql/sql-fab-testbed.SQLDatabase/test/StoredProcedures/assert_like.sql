CREATE   PROC [test].[assert_like]
	@message nvarchar(max),
	@expected_pattern nvarchar(max),
	@actual nvarchar(max)
AS
BEGIN
	SET NOCOUNT ON;
	DECLARE @matches bit = 0;
	IF DATALENGTH(@expected_pattern) > 8000
	BEGIN
		SET @message = CONCAT(N'Unit-test fail: ',
			LEFT(@message COLLATE Latin1_General_100_CI_AS_KS_WS_SC_UTF8, 200),
			N': LIKE pattern must not exceed 8000 bytes.');
		EXEC test.throw @message = @message, @error_number = 70001;
	END;
	IF @expected_pattern IS NULL AND @actual IS NULL
		SET @matches = 1;
	ELSE IF @actual LIKE @expected_pattern
		SET @matches = 1;
	IF @matches = 1
		RETURN;
	DECLARE @expected_preview nvarchar(max) = @expected_pattern, @actual_preview nvarchar(max) = @actual;
	-- The head and tail must omit content rather than overlap.
	IF DATALENGTH(@expected_preview) > 400
		AND DATALENGTH(LEFT(@expected_preview COLLATE Latin1_General_100_CI_AS_KS_WS_SC_UTF8, 100))
			+ DATALENGTH(RIGHT(@expected_preview COLLATE Latin1_General_100_CI_AS_KS_WS_SC_UTF8, 100)) < DATALENGTH(@expected_preview)
		SET @expected_preview = LEFT(@expected_preview COLLATE Latin1_General_100_CI_AS_KS_WS_SC_UTF8, 100)
			+ N'...' + RIGHT(@expected_preview COLLATE Latin1_General_100_CI_AS_KS_WS_SC_UTF8, 100);
	IF DATALENGTH(@actual_preview) > 400
		AND DATALENGTH(LEFT(@actual_preview COLLATE Latin1_General_100_CI_AS_KS_WS_SC_UTF8, 100))
			+ DATALENGTH(RIGHT(@actual_preview COLLATE Latin1_General_100_CI_AS_KS_WS_SC_UTF8, 100)) < DATALENGTH(@actual_preview)
		SET @actual_preview = LEFT(@actual_preview COLLATE Latin1_General_100_CI_AS_KS_WS_SC_UTF8, 100)
			+ N'...' + RIGHT(@actual_preview COLLATE Latin1_General_100_CI_AS_KS_WS_SC_UTF8, 100);
	SET @message = CONCAT(LEFT(@message COLLATE Latin1_General_100_CI_AS_KS_WS_SC_UTF8, 200), N': LIKE pattern ',
		COALESCE(N'<' + @expected_preview + N'>', N'null'), N' (bytes ', DATALENGTH(@expected_pattern), N'); actual ',
		COALESCE(N'<' + @actual_preview + N'>', N'null'), N' (bytes ', DATALENGTH(@actual), N')');
	EXEC test.assert_equals @message, 1, @matches;
END;

GO

