CREATE   PROC [tests].[test.assert_equals]
AS
PRINT N'Check text, NULL, numeric, bit and date equality.';
PRINT N'Expect: equal values pass; text/float mismatches caught.';
SET NOCOUNT ON;

DECLARE @expected nvarchar(max), @actual nvarchar(max);

-- Arrange
--N/A

-- Act
EXEC test.assert_equals N'Equal text', N'value', N'value';
EXEC test.assert_equals N'Equal NULLs', NULL, NULL;
SET @expected = CAST(42 AS int);
SET @actual = 6 * 7;
EXEC test.assert_equals N'Equal integers', @expected, @actual;
SET @expected = CAST(9007199254740993 AS bigint);
SET @actual = CAST(9007199254740992 AS bigint) + 1;
EXEC test.assert_equals N'Equal big integers', @expected, @actual;
SET @expected = CAST(123.125 AS decimal(18, 4));
SET @actual = CAST(123 + 0.125 AS decimal(18, 4));
EXEC test.assert_equals N'Equal decimals', @expected, @actual;
SET @expected = CONVERT(nvarchar(32), 1.25E0, 3);
SET @actual = CONVERT(nvarchar(32), 0.5E0 + 0.75E0, 3);
EXEC test.assert_equals N'Equal floats without tolerance', @expected, @actual;
SET @expected = CAST(1 AS bit);
SET @actual = CAST(1 AS bit);
EXEC test.assert_equals N'Equal bits', @expected, @actual;
SET @expected = CAST('2026-03-04' AS date);
SET @actual = DATEFROMPARTS(2026, 3, 4);
EXEC test.assert_equals N'Equal dates', @expected, @actual;

-- Assert
IF test.is_equals(N'value', N'value') IS DISTINCT FROM 1
	OR test.is_equals(N'left', N'right') IS DISTINCT FROM 0
	OR test.is_equals(NULL, NULL) IS DISTINCT FROM 1
	OR test.is_equals(NULL, N'value') IS DISTINCT FROM 0
	OR test.is_equals(N'value', NULL) IS DISTINCT FROM 0
	THROW 51091, 'Equality predicate returned an incorrect result.', 1;

-- Arrange
--N/A

-- Act
BEGIN TRY
	EXEC test.assert_equals N'basic equality mismatch', N'left', N'right';
	EXEC test.fail_no_error;
END TRY
BEGIN CATCH
	-- Assert
	EXEC test.assert_error N'Mismatched values must fail', 70001,
		N'%Unit-test fail: basic equality mismatch%expected: <left>%but was : <right>%',
		DEFAULT;
END CATCH;

BEGIN TRY
	-- Arrange
	SET @expected = CONVERT(nvarchar(32), 1.25E0, 3);
	SET @actual = CONVERT(nvarchar(32), 1.2500000000000002E0, 3);

	-- Act
	EXEC test.assert_equals N'basic exact float mismatch', @expected, @actual;
	EXEC test.fail_no_error;
END TRY
BEGIN CATCH
	-- Assert
	EXEC test.assert_error N'Different floats must fail without tolerance', 70001,
		N'%Unit-test fail: basic exact float mismatch%expected:%but was :%', DEFAULT;
END CATCH;

GO

