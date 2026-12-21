CREATE   PROC [test].[assert_equals]
	@message nvarchar(max),
	@expected nvarchar(max),
	@actual nvarchar(max)
AS
BEGIN
	SET NOCOUNT ON;
	IF test.is_equal(@expected, @actual) <> 1
	BEGIN
		SET @message = CONCAT(N'Unit-test fail: ', @message, CHAR(13), CHAR(10),
			N'expected: ', COALESCE(N'<' + @expected + N'>', N'null'), CHAR(13), CHAR(10),
			N'but was : ', COALESCE(N'<' + @actual + N'>', N'null'));
		EXEC test.throw @message = @message, @error_number = 70001;
	END;
END;

GO

