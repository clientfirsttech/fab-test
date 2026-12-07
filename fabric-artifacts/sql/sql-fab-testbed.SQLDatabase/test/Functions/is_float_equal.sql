CREATE   FUNCTION [test].[is_float_equal]
(@expected float, @actual float, @tolerance float)
RETURNS bit
AS
BEGIN
	DECLARE @equal bit = 0;
	IF @tolerance IS NOT NULL AND @tolerance >= 0
	BEGIN
		IF @expected IS NULL AND @actual IS NULL
			SET @equal = 1;
		ELSE IF @expected IS NOT NULL AND @actual IS NOT NULL
		BEGIN
			IF (@expected < 0 AND @actual > 0) OR (@expected > 0 AND @actual < 0)
			BEGIN
				-- Subtracting opposite-sign values can overflow FLOAT.
				IF ABS(@actual) <= @tolerance - ABS(@expected)
					AND ABS(@expected) <= @tolerance - ABS(@actual)
					SET @equal = 1;
			END
			ELSE IF ABS(@expected - @actual) <= @tolerance
				SET @equal = 1;
		END;
	END;
	RETURN @equal;
END;

GO

