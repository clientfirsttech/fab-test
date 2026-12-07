CREATE   PROC [test].[assert_query_schemas_equal]
	@message nvarchar(max),
	@expected_query nvarchar(max),
	@actual_query nvarchar(max)
AS
BEGIN
	SET NOCOUNT ON;
	DECLARE @expected_schema_signature nvarchar(max), @context nvarchar(max);
	SET @context = CONCAT(@message, N': expected query');
	EXEC test.get_query_schema @context, @expected_query, @expected_schema_signature OUTPUT;
	EXEC test.assert_schema_signature @message, @expected_schema_signature, @actual_query;
END;

GO

