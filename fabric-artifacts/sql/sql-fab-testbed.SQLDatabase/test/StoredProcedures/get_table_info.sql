CREATE   PROC [test].[get_table_info]
	@message nvarchar(max),
	@table_name nvarchar(776),
	@qualified_name nvarchar(1035) OUTPUT,
	@object_id int OUTPUT,
	@is_temp bit OUTPUT
AS
BEGIN
	SET NOCOUNT ON;
	DECLARE @name sysname = PARSENAME(@table_name, 1), @schema sysname,
		@valid bit = 0;
	SELECT @qualified_name = NULL, @object_id = NULL, @is_temp = 0;
	IF @name IS NOT NULL AND PARSENAME(@table_name, 3) IS NULL
		AND PARSENAME(@table_name, 4) IS NULL
	BEGIN
		IF UNICODE(@name) = 35 AND PARSENAME(@table_name, 2) IS NULL
		BEGIN
			IF CAST(SERVERPROPERTY('EngineEdition') AS int) = 11
			BEGIN
				SET @message = CONCAT(N'Unit-test fail: ', @message,
					N': Fabric table assertions require persistent user tables/views, not #temp tables.');
				EXEC test.throw @message = @message, @error_number = 70001;
				RETURN;
			END;
			SET @is_temp = 1;
			SET @qualified_name = QUOTENAME(@name);
			SET @object_id = OBJECT_ID(N'tempdb..' + @qualified_name, N'U');
			IF @object_id IS NOT NULL
				SET @valid = 1;
		END
		ELSE
		BEGIN
			SET @object_id = OBJECT_ID(@table_name);
			IF EXISTS (SELECT 1 FROM sys.objects WHERE object_id = @object_id AND type IN ('U', 'V'))
			BEGIN
				SELECT @schema = OBJECT_SCHEMA_NAME(@object_id), @name = OBJECT_NAME(@object_id);
				SET @qualified_name = QUOTENAME(@schema) + N'.' + QUOTENAME(@name);
				SET @valid = 1;
			END;
		END;
	END;
	SET @message = CONCAT(@message, N': expected a visible user table/view in this database or a SQL Server #temp table: ',
		COALESCE(@table_name, N'<null>'));
	EXEC test.assert_equals @message, 1, @valid;
END;

GO

