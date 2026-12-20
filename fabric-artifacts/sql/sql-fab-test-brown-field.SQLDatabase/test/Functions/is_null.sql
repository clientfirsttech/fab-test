CREATE   FUNCTION [test].[is_null](@value varbinary(max))
RETURNS bit
AS
BEGIN
	RETURN CASE WHEN @value IS NULL THEN 1 ELSE 0 END;
END;

GO

