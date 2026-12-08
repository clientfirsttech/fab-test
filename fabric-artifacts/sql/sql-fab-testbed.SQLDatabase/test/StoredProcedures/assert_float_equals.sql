CREATE   PROC [test].[assert_float_equals]
	@message nvarchar(max),
	@expected float,
	@actual float,
	@tolerance float
AS
BEGIN
	SET NOCOUNT ON;
	IF test.is_float_equal(@expected, @actual, @tolerance) <> 1
	BEGIN
		IF @tolerance IS NULL OR @tolerance < 0
			SET @message = CONCAT(N'Unit-test fail: ', @message, CHAR(13), CHAR(10),
				N'Absolute tolerance must be non-negative and not NULL.');
		ELSE
			SET @message = CONCAT(N'Unit-test fail: ', @message, CHAR(13), CHAR(10),
				N'expected: ', COALESCE(N'<' + CONVERT(nvarchar(32), @expected, 3) + N'>', N'null'),
				CHAR(13), CHAR(10),
				N'but was : ', COALESCE(N'<' + CONVERT(nvarchar(32), @actual, 3) + N'>', N'null'),
				CHAR(13), CHAR(10),
				N'absolute tolerance: <', CONVERT(nvarchar(32), @tolerance, 3), N'>');
		EXEC test.throw @message = @message, @error_number = 70001;
	END;
END;

GO

