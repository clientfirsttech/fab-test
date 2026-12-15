CREATE   PROCEDURE [tests].[replicate@dimensions]
	@number int = 1,
	@text nvarchar(max) = N'a'
AS
BEGIN
	SET NOCOUNT ON;
	DECLARE @expected bigint, @actual bigint;

	-- Arrange
	SET @expected = @number * DATALENGTH(@text);

	-- Act
	SET @actual = DATALENGTH(REPLICATE(@text, @number));

	-- Assert
	EXEC test.assert_equals N'REPLICATE byte length', @expected, @actual;
END;

GO

