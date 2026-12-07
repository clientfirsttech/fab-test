CREATE   PROC [test].[assert_not_null]
	@message nvarchar(max),
	@value varbinary(max)
AS
BEGIN
	SET NOCOUNT ON;
	IF test.is_not_null(@value) <> 1
	BEGIN
		SET @message = CONCAT(N'Unit-test fail: ', @message);
		EXEC test.throw @message = @message, @error_number = 70001;
	END;
END;

GO

