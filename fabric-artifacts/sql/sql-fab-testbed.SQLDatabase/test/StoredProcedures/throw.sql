CREATE   proc [test].[throw]
  @message nvarchar(max)
, @proc_id int = null
, @error_number int = 70000
as

	if @proc_id is not null
	begin
		set @message += concat('
<Procedure:> ', isnull(
		quotename(
		object_schema_name(@proc_id)
		)
		+ '.'
		+ quotename(
		object_name(@proc_id)
		)
		, @proc_id)
		);
	end

	set @message = replace(@message, '%', '%%');

	throw @error_number, @message, 1;

GO

