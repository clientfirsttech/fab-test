CREATE   PROC [test].[fail]
	@message nvarchar(1000) = NULL
AS
BEGIN
	SET NOCOUNT ON;
	DECLARE @failure nvarchar(1030) = CONCAT(N'Unit-test fail: <<No error>>',
		CASE WHEN DATALENGTH(@message) > 0 THEN N': ' ELSE N'' END, @message);
	EXEC test.throw @message = @failure, @error_number = 70001;
END;

GO

