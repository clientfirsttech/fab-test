CREATE   PROC [test].[assert_not_equals]
	@message nvarchar(max),
	@expected nvarchar(max),
	@actual nvarchar(max)
AS
BEGIN
	SET NOCOUNT ON;
	IF test.is_equal(@expected, @actual) = 1
	BEGIN
		SET @message = CONCAT(N'Unit-test fail: ', @message,
			N': values must differ; both compare equal to ', COALESCE(N'<' + @expected + N'>', N'null'), N'.');
		EXEC test.throw @message = @message, @error_number = 70001;
	END;
END;

GO

