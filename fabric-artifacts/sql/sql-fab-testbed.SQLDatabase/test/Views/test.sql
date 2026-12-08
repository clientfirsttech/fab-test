CREATE   view [test].[test]
as
select test_proc_full_name, tested_object_full_name, tested_object_schema_name,
	tested_object_name, tested_action, test_proc_name, tested_object_main_schema_name
from test.test_procedures
where test_proc_schema_name = N'tests'

GO

