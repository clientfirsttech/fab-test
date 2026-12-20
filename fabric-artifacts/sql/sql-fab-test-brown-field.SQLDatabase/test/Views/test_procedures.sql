CREATE   view [test].[test_procedures]
as
select concat(quotename(s.name), '.', quotename(p.name))
	   as test_proc_full_name
	 , quotename(parsed.tested_object_schema_name) + '.' + quotename(parsed.tested_object_name)
	   as tested_object_full_name
	 , parsed.tested_object_schema_name
	 , parsed.tested_object_name
	 , iif(const.action_separator_index > 0, stuff(binary_name.value, 1, const.action_separator_index, '') collate database_default
	   , null
	   )	  as tested_action
	 , p.name as test_proc_name
	 , case 
			when parsed.tested_object_schema_name = 'private' then
				parsename(parsed.tested_object_name, 2)
			else parsed.tested_object_schema_name 
		end as tested_object_main_schema_name
	 , s.name as test_proc_schema_name
	 , p.object_id as test_proc_id
from sys.procedures as p
	join sys.schemas as s
		on p.schema_id = s.schema_id
	cross apply (select p.name collate Latin1_General_100_BIN2 as value) as binary_name
	outer apply (
		select charindex('.', left(binary_name.value, charindex('@', binary_name.value + '@') - 1)) as schema_separator_index
			 , charindex('@', binary_name.value) as action_separator_index) as const
	outer apply (
		select iif(const.schema_separator_index > 0, left(binary_name.value, const.schema_separator_index - 1), null) collate database_default as tested_object_schema_name
			 , case when const.schema_separator_index > 0 then
			     substring(binary_name.value
				   , const.schema_separator_index + 1
				   , len(binary_name.value) - const.schema_separator_index
				   - iif(const.action_separator_index > 0
				   , len(binary_name.value) - const.action_separator_index + 1
				   , 0)
				   )
			   else left(binary_name.value, iif(const.action_separator_index > 0, const.action_separator_index - 1, len(binary_name.value)))
			   end collate database_default
			   as tested_object_name) as parsed
where not (cast(serverproperty('EngineEdition') as int) = 11 and s.name = N'tests'
	and p.name in (N'data_types@basic', N'test.assert_resultset_equals'))

GO

