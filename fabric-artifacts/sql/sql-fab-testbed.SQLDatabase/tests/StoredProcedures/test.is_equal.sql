CREATE   PROC [tests].[test.is_equal]
AS
PRINT N'Check scalar equality and shallow ordered JSON.';
PRINT N'Expect: column order ignored; rows/types stay exact.';
SET NOCOUNT ON;

DECLARE @actual bit;

-- Arrange
--N/A

-- Act
SET @actual = test.is_equal(NULL, NULL);

-- Assert
IF @actual IS DISTINCT FROM 1
	THROW 51091, 'NULL equality failed.', 1;

-- Arrange
--N/A

-- Act
SET @actual = test.is_equal(NULL, N'');

-- Assert
IF @actual IS DISTINCT FROM 0
	THROW 51091, 'NULL versus text failed.', 1;

-- Arrange
--N/A

-- Act
SET @actual = test.is_equal(N'value', N'value');

-- Assert
IF @actual IS DISTINCT FROM 1
	THROW 51091, 'Literal equality failed.', 1;

-- Arrange
--N/A

-- Act
SET @actual = test.is_equal(N'left', N'right');

-- Assert
IF @actual IS DISTINCT FROM 0
	THROW 51091, 'Different text failed.', 1;

-- Arrange
--N/A

-- Act
SET @actual = test.is_equal(N'001.50', N'1.5');

-- Assert
IF @actual IS DISTINCT FROM 1
	THROW 51091, 'Scalar numeric shortcut failed.', 1;

-- Arrange
--N/A

-- Act
SET @actual = test.is_equal(N'[{"id":1,"v":"a"}]', N'[{"v":"a","id":1}]');

-- Assert
IF @actual IS DISTINCT FROM 1
	THROW 51091, 'Column order failed.', 1;

-- Arrange
--N/A

-- Act
SET @actual = test.is_equal(N'[{"id":1},{"id":2}]', N'[{"id":2},{"id":1}]');

-- Assert
IF @actual IS DISTINCT FROM 0
	THROW 51091, 'Row order failed.', 1;

-- Arrange
--N/A

-- Act
SET @actual = test.is_equal(N'[1]', N'[1.0]');

-- Assert
IF @actual IS DISTINCT FROM 0
	THROW 51091, 'Numeric spelling failed.', 1;

-- Arrange
--N/A

-- Act
SET @actual = test.is_equal(N'0.000000000000000000001', N'0');

-- Assert
IF @actual IS DISTINCT FROM 0
	THROW 51091, 'Tiny nonzero decimal rounded to zero.', 1;

-- Arrange
--N/A

-- Act
SET @actual = test.is_equals(N'1.000000000000000000001', N'1.000000000000000000002');

-- Assert
IF @actual IS DISTINCT FROM 0
	THROW 51091, 'Equality alias rounded different high-precision decimals.', 1;

-- Arrange
--N/A

-- Act
SET @actual = test.is_equal(N'0.000000000000000000005', N'0.00000000000000000001');

-- Assert
IF @actual IS DISTINCT FROM 0
	THROW 51091, 'Decimal rounding boundary produced false equality.', 1;

-- Arrange
--N/A

-- Act
BEGIN TRY
	EXEC test.assert_equals N'Tiny decimal regression.', N'0', N'0.000000000000000000001';
	EXEC test.fail_no_error;
END TRY
BEGIN CATCH
	-- Assert
	IF ERROR_NUMBER() <> 70001 OR ERROR_MESSAGE() NOT LIKE N'%Tiny decimal regression.%'
		THROW 51091, 'assert_equals accepted a rounded decimal or raised the wrong error.', 1;
END CATCH;

-- Arrange
--N/A

-- Act
SET @actual = test.is_equal(N'[1]', N'["1"]');

-- Assert
IF @actual IS DISTINCT FROM 0
	THROW 51091, 'JSON types failed.', 1;

-- Arrange
--N/A

-- Act
SET @actual = test.is_equal(N'[{"id":null}]', N'[{}]');

-- Assert
IF @actual IS DISTINCT FROM 0
	THROW 51091, 'NULL versus absent property failed.', 1;

-- Arrange
--N/A

-- Act
SET @actual = test.is_json_equal(N'[{"id":1,"v":"a"}]', N'[{"v":"a","id":1}]');

-- Assert
IF @actual IS DISTINCT FROM 1
	THROW 51091, 'Direct JSON column order failed.', 1;

-- Arrange
--N/A

-- Act
SET @actual = test.is_json_equal(N'[{"id":1},{"id":2}]', N'[{"id":2},{"id":1}]');

-- Assert
IF @actual IS DISTINCT FROM 0
	THROW 51091, 'Direct JSON row order failed.', 1;

-- Arrange
--N/A

-- Act
SET @actual = test.is_json_equal(N'[1]', N'[1.0]');

-- Assert
IF @actual IS DISTINCT FROM 0
	THROW 51091, 'Direct JSON numeric spelling failed.', 1;

-- Arrange
--N/A

-- Act
SET @actual = test.is_json_equal(N'[1]', N'["1"]');

-- Assert
IF @actual IS DISTINCT FROM 0
	THROW 51091, 'Direct JSON types failed.', 1;

-- Arrange
--N/A

-- Act
SET @actual = test.is_json_equal(N'[{"id":null}]', N'[{}]');

-- Assert
IF @actual IS DISTINCT FROM 0
	THROW 51091, 'Direct JSON NULL versus absent failed.', 1;

GO

