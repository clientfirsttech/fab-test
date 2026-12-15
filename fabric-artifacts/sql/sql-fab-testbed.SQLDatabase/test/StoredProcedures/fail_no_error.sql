CREATE   PROC [test].[fail_no_error]
AS
BEGIN
	SET NOCOUNT ON;
	EXEC test.throw @message = N'Unit-test fail: <<No error>>', @error_number = 70001;
END;

GO

