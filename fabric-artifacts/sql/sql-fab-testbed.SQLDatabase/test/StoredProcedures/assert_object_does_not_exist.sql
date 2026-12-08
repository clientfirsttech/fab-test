CREATE   PROC [test].[assert_object_does_not_exist]
	@message nvarchar(max),
	@object_name nvarchar(776)
AS
BEGIN
	SET NOCOUNT ON;
	DECLARE @exists bit, @name nvarchar(1035) = @object_name, @base sysname = PARSENAME(@object_name, 1);
	IF @object_name IS NULL OR TRIM(@object_name) = N'' OR @base IS NULL
	BEGIN
		SET @message = CONCAT(@message, N': object name must not be NULL, empty or invalid.');
		EXEC test.assert_not_null @message, NULL;
		RETURN;
	END;
	IF UNICODE(@base) = 35 AND PARSENAME(@object_name, 2) IS NULL
		AND PARSENAME(@object_name, 3) IS NULL AND PARSENAME(@object_name, 4) IS NULL
		SET @name = N'tempdb..' + QUOTENAME(@base);
	SET @exists = CASE WHEN OBJECT_ID(@name) IS NOT NULL THEN 1 ELSE 0 END;
	SET @message = CONCAT(@message, N': object must not exist: ', @object_name);
	EXEC test.assert_equals @message, 0, @exists;
END;

GO

