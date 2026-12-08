CREATE   FUNCTION [test].[is_equals]
(@expected nvarchar(max), @actual nvarchar(max))
RETURNS bit
AS
BEGIN
	RETURN test.is_equal(@expected, @actual);
END;

GO

