CREATE   proc [test].[run]
  @test_names nvarchar(max) = null -- | separated exact names or LIKE patterns
, @exclude_test_names nvarchar(max) = null -- | separated exact names or LIKE patterns
, @test_schemas nvarchar(max) = null -- test-procedure schemas; defaults to tests
, @exclude_test_schemas nvarchar(max) = null
, @max_failures int = null
, @before_each_sql nvarchar(max) = null
, @log_proc_name nvarchar(256) = null
, @tested_object_schemas nvarchar(max) = null
, @exclude_tested_object_schemas nvarchar(max) = null
, @after_each_sql nvarchar(max) = null
, @before_all_sql nvarchar(max) = null
, @after_all_sql nvarchar(max) = null
, @registration_scope nvarchar(max) = null
as

set nocount on

declare @proc_id int = object_id(N'[test].[run]')
	, @engine_edition int = cast(serverproperty('EngineEdition') as int)
	, @error_line int

declare @full_proc_name nvarchar(max)
, @log_message nvarchar(max)

set @max_failures = isnull(@max_failures, 1000000)

if @log_proc_name is null set @log_proc_name = 'test.log'

if @@trancount > 0
begin
	if @engine_edition = 11
		exec test.throw @message = 'Tests cannot be run in transaction', @proc_id = @proc_id;
	else
		exec sys.sp_executesql N'SET XACT_ABORT OFF;
			EXEC test.throw @message = N''Tests cannot be run in transaction'', @proc_id = @id;',
			N'@id int', @id = @proc_id;
end

if @engine_edition <> 11
	exec sys.sp_executesql N'IF (@@OPTIONS & 2) = 2
		EXEC test.throw @message = N''Tests cannot be run with implicit transactions enabled'', @proc_id = @id;',
		N'@id int', @id = @proc_id

declare @scope nvarchar(max) = @registration_scope
if @engine_edition <> 11 and @registration_scope is null
	exec sys.sp_executesql N'SELECT @scope = CONVERT(nvarchar(4000), SESSION_CONTEXT(N''ttest:vectors:scope''));',
		N'@scope nvarchar(4000) OUTPUT', @scope = @scope output
if @scope is null set @scope = N'global'
if @engine_edition = 11 and @scope <> N'global'
	exec test.throw @message = N'Fabric Warehouse supports only global registration scope.' ;
if not (
	(@scope collate Latin1_General_100_BIN2 = N'session' and datalength(@scope) = 14)
	or (@scope collate Latin1_General_100_BIN2 = N'global' and datalength(@scope) = 12))
	exec test.throw @message = N'Vector scope must be exactly session or global.';

-- NULL names and duplicate results raise 50000 instead of table constraint errors.
declare @results nvarchar(max) = N'[]',
	@result_records nvarchar(max) = N'', @current_result nvarchar(max),
	@result_count bigint = 0, @selection_results nvarchar(max) = N'[]',
	@duplicate_selection bit, @selection_recorded bit
	, @test_list nvarchar(max)
	, @available_count int

declare @is_fail int
, @fail_message nvarchar(max)
, @fail_message_start int
, @fail_message_tag nvarchar(max) = 'Unit-test fail:'
, @fail_message_prefix nvarchar(max) = N'Conversion failed when converting the nvarchar value '''
, @fail_message_tail nvarchar(max) = ''' to data type int.'
, @conversion_message nvarchar(max)
, @start_time datetime
, @duration_millis int

if @test_schemas is not null and not exists (
	select 1 from test.test_procedures t
	join string_split(@test_schemas, ',') s on trim(s.value) = t.test_proc_schema_name)
	exec test.throw @message = N'No test procedures found in the requested schemas.';

;with tokens as (
	select N'include' as kind, trim(value) as token, ordinal
	from string_split(@test_names, '|', 1)
	union all
	select N'exclude', trim(value), ordinal
	from string_split(@exclude_test_names, '|', 1)
	union all
	select N'include', N'', cast(1 as bigint) where @test_names = N''
		and not exists (select 1 from string_split(@test_names, '|', 1))
), resolved as (
	select kind, token, ordinal,
		case when parsename(token, 3) is null and parsename(token, 4) is null
			then object_id(token, N'P') end as proc_id
	from tokens
), matches as (
	select t.test_proc_id, n.kind, n.token, n.ordinal
	from test.test_procedures t
	cross join resolved n
	cross apply (select quotename(t.test_proc_schema_name) + N'.' as prefix) q
	cross apply (select substring(n.token, len(q.prefix) + 1, len(n.token)) as suffix) s
	cross apply (select case
		when left(n.token, len(q.prefix)) = q.prefix then
			replace(replace(replace(t.test_proc_schema_name, N'[', N'[[]'), N'%', N'[%]'), N'_', N'[_]')
			+ N'.' + s.suffix
		when left(n.token, 1) = N'[' and charindex(N'].', n.token) > 0 then null
		else n.token end as pattern) p
	where (n.proc_id is not null and n.proc_id = t.test_proc_id)
		or (n.proc_id is null
			and t.test_proc_schema_name + N'.' + t.test_proc_name like p.pattern)
), selected as (
	select t.test_proc_id, t.test_proc_full_name, t.test_proc_name,
		t.test_proc_schema_name, t.tested_object_main_schema_name, m.ordinal
	from test.test_procedures t
	left join matches m on m.test_proc_id = t.test_proc_id and m.kind = N'include'
	where @test_names is null or m.token is not null
	union all
	select null, null, null, null, null, n.ordinal
	from resolved n
	where n.kind = N'include' and not exists (
		select 1 from matches m where m.kind = n.kind and m.ordinal = n.ordinal)
)
select @test_list = concat(N'[', string_agg(
	cast(json_object('test_proc_full_name': t.test_proc_full_name,
		'display_name': t.test_proc_name, 'test_schema': t.test_proc_schema_name,
		'main_schema': t.tested_object_main_schema_name) as nvarchar(max)), N',')
	within group (order by isnull(t.ordinal, 0), t.test_proc_full_name), N']')
from selected t
where (t.test_proc_id is null or (
	(@test_schemas is null and (@test_names is not null or t.test_proc_schema_name = N'tests')
		or exists (select 1 from string_split(@test_schemas, ',') s
			where trim(s.value) = t.test_proc_schema_name))
	and not exists (select 1 from string_split(@exclude_test_schemas, ',') s
		where trim(s.value) = t.test_proc_schema_name)
	and (@tested_object_schemas is null or exists (
		select 1 from string_split(@tested_object_schemas, ',') s
		where trim(s.value) = t.tested_object_main_schema_name))
	and not exists (select 1 from string_split(@exclude_tested_object_schemas, ',') s
		where trim(s.value) = t.tested_object_main_schema_name)))
	and not exists (select 1 from matches m
		where m.kind = N'exclude' and m.test_proc_id = t.test_proc_id);

select @available_count = count(*)
from test.test_procedures t
where (@test_schemas is not null and exists (
	select 1 from string_split(@test_schemas, ',') s where trim(s.value) = t.test_proc_schema_name))
	or (@test_schemas is null and (
		t.test_proc_schema_name in (
			select test_schema from openjson(@test_list) with (test_schema nvarchar(128)))
		or (t.test_proc_schema_name = N'tests' and not exists (
			select 1 from openjson(@test_list) with (test_schema nvarchar(128))
			where test_schema is not null))));
declare @test_no bigint = 0
	, @test_count bigint = (select count_big(*) from openjson(@test_list))
	, @snapshot nvarchar(max) = N'[]'
	, @rows nvarchar(max)
	, @snapshot_sql nvarchar(max)
	, @dimension_sql nvarchar(max)
	, @dimension_rows nvarchar(max)
	, @domains nvarchar(max)
	, @domain_no int
	, @domain_count int
	, @parameter_name nvarchar(128)
	, @value_count bigint
	, @product bigint
	, @procedure_count bigint
	, @arguments nvarchar(max)
	, @joins nvarchar(max)
	, @alias nvarchar(32)
	, @phase int = 1
	, @source nvarchar(9)
	, @vector_table nvarchar(128) = case when @scope = N'session'
		then N'#test_vectors' else N'[test].[test_vectors]' end
	, @vector_table_id int = case when @scope = N'session'
		then object_id(N'tempdb..#test_vectors') else object_id(N'[test].[test_vectors]', N'U') end
	, @dimension_table nvarchar(128) = case when @scope = N'session'
		then N'#test_dimension_values' else N'[test].[test_dimension_values]' end
	, @dimension_table_id int = case when @scope = N'session'
		then object_id(N'tempdb..#test_dimension_values') else object_id(N'[test].[test_dimension_values]', N'U') end
	, @has_cases bit = 0
	, @selected_count bigint = 0
	, @planned_count bigint = 0
	, @case_count bigint
	, @case_no bigint
	, @invocation_no bigint = 0
	, @parameters nvarchar(max)
	, @call nvarchar(max)
	, @display_name nvarchar(max)
	, @case_label nvarchar(max)
	, @main_schema nvarchar(max)
	, @is_registered bit
	, @stop bit = 0
	, @all_started bit = 0
	, @after_each_attempted bit = 0
	, @legacy_error_message nvarchar(128)
	, @legacy_error_state tinyint

create table #test_run_dimension_values (
	procedure_name varchar(2048) collate Latin1_General_100_BIN2_UTF8 not null,
	parameter_name varchar(512) collate Latin1_General_100_BIN2_UTF8 not null,
	value varchar(max) collate Latin1_General_100_BIN2_UTF8 not null
)
create table #test_run_cases (
	work_no bigint not null,
	parameters varchar(max) collate Latin1_General_100_BIN2_UTF8 not null
)

-- Read each store separately; Warehouse storage queries must not join private temp tables.
if @vector_table_id is not null
	set @snapshot_sql = N'SELECT @rows = CONCAT(N''['', STRING_AGG(
		CAST(JSON_OBJECT(''parameters'': CONVERT(nvarchar(max), parameters)) AS nvarchar(max)),
		N'',''), N'']'') FROM ' + @vector_table + N'
		WHERE CONVERT(nvarchar(max), procedure_name) COLLATE Latin1_General_100_BIN2
			= @name COLLATE Latin1_General_100_BIN2;'
if @dimension_table_id is not null
	set @dimension_sql = N'SELECT @rows = CONCAT(N''['', STRING_AGG(
		CAST(JSON_OBJECT(''parameter_name'': CONVERT(nvarchar(max), parameter_name),
			''value'': CONVERT(nvarchar(max), value)) AS nvarchar(max)),
		N'',''), N'']'') FROM ' + @dimension_table + N'
		WHERE CONVERT(nvarchar(max), procedure_name) COLLATE Latin1_General_100_BIN2
			= @name COLLATE Latin1_General_100_BIN2;'

while @test_no < @test_count begin
	select @full_proc_name = test_proc_full_name
	from openjson(@test_list, concat('$[', @test_no, ']'))
		with (test_proc_full_name nvarchar(max))
	set @procedure_count = null
	select @procedure_count = case_count
	from openjson(@snapshot)
		with (procedure_name nvarchar(max), case_count bigint)
	where procedure_name collate Latin1_General_100_BIN2
		= @full_proc_name collate Latin1_General_100_BIN2

	if @procedure_count is null begin
		set @rows = N'[]'
		set @dimension_rows = N'[]'
		begin try
			if @snapshot_sql is not null and @full_proc_name is not null
				exec sys.sp_executesql @snapshot_sql,
					N'@name nvarchar(max), @rows nvarchar(max) OUTPUT',
					@name = @full_proc_name, @rows = @rows output
			if @dimension_sql is not null and @full_proc_name is not null
				exec sys.sp_executesql @dimension_sql,
					N'@name nvarchar(max), @rows nvarchar(max) OUTPUT',
					@name = @full_proc_name, @rows = @dimension_rows output
		end try
		begin catch
			throw;
		end catch

		insert #test_run_dimension_values (procedure_name, parameter_name, value)
		select convert(varchar(max), @full_proc_name collate Latin1_General_100_BIN2_UTF8),
			convert(varchar(max), parameter_name collate Latin1_General_100_BIN2_UTF8),
			convert(varchar(max), value collate Latin1_General_100_BIN2_UTF8)
		from openjson(@dimension_rows)
			with (parameter_name nvarchar(128), value nvarchar(max))

		select @domains = concat(N'[', string_agg(cast(json_object(
			'parameter_name': parameter_name, 'value_count': value_count) as nvarchar(max)), N',')
			within group (order by parameter_name collate Latin1_General_100_BIN2), N']')
		from (
			select parameter_name collate Latin1_General_100_BIN2 as parameter_name, count_big(*) as value_count
			from openjson(@dimension_rows) with (parameter_name nvarchar(128))
			group by parameter_name collate Latin1_General_100_BIN2
		) as d
		set @domain_count = (select count(*) from openjson(@domains))
		set @product = iif(@domain_count = 0, 0, 1)
		set @domain_no = 0
		while @domain_no < @domain_count begin
			select @value_count = value_count
			from openjson(@domains, concat('$[', @domain_no, ']')) with (value_count bigint)
			if @product > 9223372036854775807 / @value_count
				exec test.throw @message = N'Dimension case count exceeds BIGINT.';
			set @product *= @value_count
			set @domain_no += 1
		end
		set @procedure_count = (select count_big(*) from openjson(@rows))
		if @procedure_count > 0 or @product > 0 set @has_cases = 1
		if @procedure_count > 9223372036854775807 - @product
			exec test.throw @message = N'Planned case count exceeds BIGINT.';
		set @procedure_count += @product
		if @procedure_count = 0 set @procedure_count = 1
		if @full_proc_name is not null begin
			set @selected_count += 1
			set @snapshot = json_modify(@snapshot, 'append $', json_query(json_object(
				'procedure_name': @full_proc_name, 'cases': json_query(@rows),
				'domains': json_query(@domains), 'case_count': @procedure_count)))
		end
	end

	if @planned_count > 9223372036854775807 - @procedure_count
		exec test.throw @message = N'Planned case count exceeds BIGINT.';
	set @planned_count += @procedure_count
	set @test_no += 1
end
begin try
if @planned_count > 0 begin
	set @all_started = 1
	if @before_all_sql is not null
		exec sys.sp_executesql @stmt = @before_all_sql
end
end try
begin catch
	if @@trancount > 0 rollback;
	if @all_started = 1 and @after_all_sql is not null begin
		begin try
			exec sys.sp_executesql @stmt = @after_all_sql
		end try
		begin catch
			if @@trancount > 0 rollback;
			print concat(N'WARNING: after_all_sql cleanup failed: ', error_message());
		end catch
	end;
	throw;
end catch
while @phase <= 2 and @stop = 0 begin
set @test_no = 0

while @test_no < @test_count begin
	begin try
	select @full_proc_name = test_proc_full_name, @display_name = display_name, @main_schema = main_schema
	from openjson(@test_list, concat('$[', @test_no, ']'))
		with (test_proc_full_name nvarchar(max), display_name nvarchar(max), main_schema nvarchar(max))

	set @test_no += 1
	set @rows = N'[]'
	select @duplicate_selection = iif(exists (
		select 1 from openjson(@selection_results) with (test_name nvarchar(max), selection_entry_index bigint)
		where test_name collate Latin1_General_100_BIN2 = @full_proc_name collate Latin1_General_100_BIN2
			and selection_entry_index <> @test_no), 1, 0),
		@selection_recorded = iif(exists (
		select 1 from openjson(@selection_results) with (selection_entry_index bigint)
		where selection_entry_index = @test_no), 1, 0)
	set @domains = N'[]'
	select @rows = cases, @domains = domains
	from openjson(@snapshot)
		with (procedure_name nvarchar(max), cases nvarchar(max) as json, domains nvarchar(max) as json)
	where procedure_name collate Latin1_General_100_BIN2
		= @full_proc_name collate Latin1_General_100_BIN2
	delete from #test_run_cases
	set @is_registered = 1
	set @source = iif(@phase = 1, N'explicit', N'dimension')
	if @phase = 1 begin
		insert #test_run_cases (work_no, parameters)
		select convert(bigint, [key]) + 1,
			convert(varchar(max), parameters collate Latin1_General_100_BIN2_UTF8)
		from openjson(@rows)
			cross apply openjson(value) with (parameters nvarchar(max)) as v
		if not exists (select 1 from #test_run_cases) and @domains = N'[]' begin
			insert #test_run_cases values (1, '')
			set @is_registered = 0
			set @source = N'static'
		end
	end
	else begin
		set @domain_no = 0
		set @domain_count = (select count(*) from openjson(@domains))
		set @arguments = N'CAST(N'''' AS nvarchar(max))'
		set @joins = N''
		while @domain_no < @domain_count begin
			select @parameter_name = parameter_name
			from openjson(@domains, concat('$[', @domain_no, ']'))
				with (parameter_name nvarchar(128))
			set @alias = concat(N'd', @domain_no + 1)
			set @arguments += N' + N''' + iif(@domain_no = 0, N'', N', ')
				+ replace(@parameter_name, N'''', N'''''') + N' = '' + CONVERT(nvarchar(max), ' + @alias + N'.value)'
			set @joins += iif(@domain_no = 0, N'', N' CROSS JOIN ')
				+ N'(SELECT value FROM #test_run_dimension_values
					WHERE procedure_name = @name COLLATE Latin1_General_100_BIN2_UTF8
						AND parameter_name = N''' + replace(@parameter_name, N'''', N'''''')
				+ N''' COLLATE Latin1_General_100_BIN2_UTF8) AS ' + @alias
			set @domain_no += 1
		end
		if @domain_count > 0 begin
			set @snapshot_sql = N'BEGIN TRY
				INSERT #test_run_cases (work_no, parameters)
				SELECT ROW_NUMBER() OVER (ORDER BY (SELECT NULL)),
					CASE WHEN DATALENGTH(encoded) > 16777216 THEN NULL ELSE encoded END
				FROM ' + @joins + N'
				CROSS APPLY (SELECT CONVERT(varchar(max), (' + @arguments
				+ N') COLLATE Latin1_General_100_BIN2_UTF8) AS encoded) AS args;
			END TRY
			BEGIN CATCH
				THROW;
			END CATCH;'
			exec sys.sp_executesql @snapshot_sql, N'@name nvarchar(max)', @name = @full_proc_name
		end
	end
	set @case_count = (select count_big(*) from #test_run_cases)
	set @case_no = 0
	end try
	begin catch
		if @@trancount > 0 rollback;
		if @all_started = 1 and @after_all_sql is not null begin
			begin try
				exec sys.sp_executesql @stmt = @after_all_sql
			end try
			begin catch
				if @@trancount > 0 rollback;
				print concat(N'WARNING: after_all_sql cleanup failed: ', error_message());
			end catch
		end;
		throw;
	end catch

	while @case_no < @case_count begin
		set @case_no += 1
		select @parameters = convert(nvarchar(max), parameters)
		from #test_run_cases where work_no = @case_no
		set @call = N'EXEC ' + @full_proc_name
			+ case when @is_registered = 1 then N' ' + @parameters else N'' end + N';'
		set @case_label = case when @is_registered = 1
			then concat(@display_name, N' (', @parameters, N')') else @display_name end
		if @invocation_no = 9223372036854775807
			exec test.throw @message = N'Case invocation count exceeds BIGINT.';
		set @invocation_no += 1

	set @after_each_attempted = 0
	set @legacy_error_message = null
	set @current_result = null
	begin try
	if @before_each_sql is not null begin
		begin try
			exec sys.sp_executesql @stmt = @before_each_sql
			exec @log_proc_name @message = 'Before each test case', @data = @before_each_sql, @proc_id = @proc_id
		end try
		begin catch
			if @@trancount > 0 rollback;
			throw;
		end catch
	end

	print '################################################################################################
Running ' + @full_proc_name

	if @is_registered = 1 begin
		set @log_message = concat(N'Start exec source=', @source, N' invocation=', @invocation_no)
		begin try
			exec @log_proc_name @message = @log_message, @data = @call, @proc_id = @proc_id
		end try
		begin catch
			if @@trancount > 0 rollback;
			throw;
		end catch
	end

	begin try

		set @start_time = getutcdate()

		if @is_registered = 1
			exec sys.sp_executesql @stmt = @call
		else
			exec @full_proc_name

		set @duration_millis = datediff(millisecond, @start_time, getutcdate())

		if @full_proc_name is null
			raiserror('Test name cannot be NULL', 16, 2);

		if @duplicate_selection = 1
			raiserror('Duplicate test result', 14, 1);

		set @current_result = json_object(
			  'test_name': @full_proc_name
			, 'selection_entry_index': @test_no
			, 'invocation_no': @invocation_no
			, 'source': @source
			, 'call': @call
			, 'display_name': @case_label
			, 'main_schema': @main_schema
			, 'is_failed': 0
			, 'is_error': 0
			, 'is_success': 1
			, 'duration_millis': @duration_millis)

		set @log_message = concat('[PASS] Duration ',
			cast(@duration_millis / 1000.0 as decimal(12, 1)), 'sec')
		raiserror(@log_message, 0, 1) with nowait;
	end try
	begin catch

		set @duration_millis = datediff(millisecond, @start_time, getutcdate())

		if @@trancount > 0
			rollback tran

		set @fail_message = error_message()
		set @error_line = null
		-- Keep unsupported diagnostics out of Fabric's compiled procedure body.
		if @engine_edition <> 11
			exec sys.sp_executesql N'SET @line_no = ERROR_LINE();',
				N'@line_no int OUTPUT', @line_no = @error_line output

		set @fail_message_start = charindex(@fail_message_tag, @fail_message)

		if error_number() = 245 and @engine_edition <> 11 and @conversion_message is null
		begin
			-- Probe the localized wrapper without depending on sys.messages placeholder syntax.
			exec sys.sp_executesql N'BEGIN TRY
				DECLARE @value int = CONVERT(int, N''Unit-test fail:'');
			END TRY
			BEGIN CATCH
				SET @message = ERROR_MESSAGE();
			END CATCH;',
				N'@message nvarchar(max) OUTPUT', @message = @conversion_message output;
			set @fail_message_prefix = left(@conversion_message,
				charindex(@fail_message_tag, @conversion_message) - 1)
			set @fail_message_tail = substring(@conversion_message,
				charindex(@fail_message_tag, @conversion_message) + len(@fail_message_tag), len(@conversion_message))
		end

		if error_number() = 70001
			and left(@fail_message, len(@fail_message_tag)) = @fail_message_tag
			select @is_fail = 1
				, @fail_message = substring(@fail_message, len(@fail_message_tag) + 1, len(@fail_message))
		else if error_number() = 245
			and @fail_message_start = len(@fail_message_prefix) + 1
			and left(@fail_message, len(@fail_message_prefix)) = @fail_message_prefix
			select @is_fail = 1
				, @fail_message = substring(@fail_message
											, @fail_message_start + len(@fail_message_tag)
											, len(@fail_message) - @fail_message_start - len(@fail_message_tag) + 1
												- case when right(@fail_message, len(@fail_message_tail)) = @fail_message_tail
													then len(@fail_message_tail) else 0 end
											)
		else
			set @is_fail = 0

		if @full_proc_name is null
		begin
			if @has_cases = 1 or @after_each_sql is not null or @after_all_sql is not null
				throw 50000, 'Test name cannot be NULL', 2;
			set @legacy_error_message = N'Test name cannot be NULL'
			set @legacy_error_state = 2
		end
		else if @duplicate_selection = 1
		begin
			if @has_cases = 1 or @after_each_sql is not null or @after_all_sql is not null
				throw 50000, 'Duplicate test result', 1;
			set @legacy_error_message = N'Duplicate test result'
			set @legacy_error_state = 1
		end
		else
			set @current_result = json_object(
				  'test_name': @full_proc_name
				, 'selection_entry_index': @test_no
				, 'invocation_no': @invocation_no
				, 'source': @source
				, 'call': @call
				, 'display_name': @case_label
				, 'main_schema': @main_schema
				, 'is_failed': @is_fail
				, 'is_error': 1 - @is_fail
				, 'is_success': 0
				, 'message': @fail_message
				, 'line_no': @error_line
				, 'duration_millis': @duration_millis)

		declare @test_proc_id int = object_id(@full_proc_name)

		set @log_message = concat('[FAIL] Duration ',
			cast(@duration_millis / 1000.0 as decimal(12, 1)), 'sec %1: %2')
		if @is_registered = 0 and @legacy_error_message is null begin
			begin try
				exec @log_proc_name @message = @log_message, @p1_str = @full_proc_name, @p2_str = @fail_message, @proc_id = @test_proc_id, @severity = 'error'
			end try
			begin catch
				if @@trancount > 0 rollback;
				throw;
			end catch
		end

		if @max_failures > 0 and @legacy_error_message is null begin
			set @max_failures -= 1
			if @max_failures = 0
				set @stop = 1
		end
	end catch

	if @current_result is not null begin
		set @result_records += case when @result_count = 0 then N'' else N',' end + @current_result
		set @result_count += 1
		if @selection_recorded = 0 begin
			set @selection_results = json_modify(@selection_results, 'append $', json_query(json_object(
				'test_name': @full_proc_name, 'selection_entry_index': @test_no)))
			set @selection_recorded = 1
		end
	end

	if @after_each_sql is not null begin
		set @after_each_attempted = 1
		begin try
			exec sys.sp_executesql @stmt = @after_each_sql
		end try
		begin catch
			if @@trancount > 0 rollback;
			if exists (select 1 from openjson(@current_result)
				with (is_success int) where is_success = 0)
			begin
				print concat(N'WARNING: after_each_sql cleanup failed: ', error_message());
				set @stop = 1;
			end
			else
				throw;
		end catch
	end

	if @is_registered = 1 begin
		declare @outcome nvarchar(8)
		select @outcome = case when is_success = 1 then N'PASS'
			when is_failed = 1 then N'FAILED' else N'ERROR' end
		from openjson(@current_result)
			with (is_success int, is_failed int)
		set @log_message = concat(N'Completed exec source=', @source, N' invocation=', @invocation_no, N' ', @outcome)
		declare @completion_data nvarchar(max) = @call
		declare @completion_severity nvarchar(8) = iif(@outcome = N'PASS', N'debug', N'error')
		if @outcome <> N'PASS' set @completion_data += NCHAR(10) + N'Message: ' + @fail_message
		begin try
			exec @log_proc_name @message = @log_message, @data = @completion_data,
				@proc_id = @proc_id, @severity = @completion_severity
		end try
		begin catch
			if @@trancount > 0 rollback;
			throw;
		end catch
	end
	end try
	begin catch
		if @@trancount > 0 rollback;
		if @after_each_sql is not null and @after_each_attempted = 0 begin
			set @after_each_attempted = 1
			begin try
				exec sys.sp_executesql @stmt = @after_each_sql
			end try
			begin catch
				if @@trancount > 0 rollback;
				print concat(N'WARNING: after_each_sql cleanup failed: ', error_message());
			end catch
		end;
		if @all_started = 1 and @after_all_sql is not null begin
			begin try
				exec sys.sp_executesql @stmt = @after_all_sql
			end try
			begin catch
				if @@trancount > 0 rollback;
				print concat(N'WARNING: after_all_sql cleanup failed: ', error_message());
			end catch
		end;
		throw;
	end catch
	-- Emit legacy static errors outside lifecycle catches so an unhandled RAISERROR can continue.
	if @legacy_error_message is not null begin
		if @legacy_error_state = 2
			raiserror(@legacy_error_message, 16, @legacy_error_state);
		else
			raiserror(@legacy_error_message, 14, @legacy_error_state);
		begin try
			exec @log_proc_name @message = @log_message, @p1_str = @full_proc_name,
				@p2_str = @fail_message, @proc_id = @test_proc_id, @severity = 'error'
		end try
		begin catch
			if @@trancount > 0 rollback;
			throw;
		end catch
		if @max_failures > 0 begin
			set @max_failures -= 1
			if @max_failures = 0 set @stop = 1
		end
	end
	if @stop = 1 break;
	end
	if @stop = 1 break;
end
set @phase += 1
end
set @results = N'[' + @result_records + N']'
if @all_started = 1 and @after_all_sql is not null begin
	begin try
		exec sys.sp_executesql @stmt = @after_all_sql
	end try
	begin catch
		if @@trancount > 0 rollback;
		if exists (select 1 from openjson(@results) with (is_success int) where is_success = 0)
			print concat(N'WARNING: after_all_sql cleanup failed: ', error_message());
		else
			throw;
	end catch
end
drop table #test_run_cases
drop table #test_run_dimension_values

if @has_cases = 1 begin
	declare @vector_failed bigint, @vector_errors bigint, @vector_success bigint
	select @vector_failed = sum(convert(bigint, is_failed)),
		@vector_errors = sum(convert(bigint, is_error)), @vector_success = sum(convert(bigint, is_success))
	from openjson(@results)
		with (is_failed int, is_error int, is_success int)

	select display_name as [test],
		format(duration_millis / 1000.0, '#0.0') as [duration, s],
		iif(is_success = 1, 'PASS', 'FAIL') as [status],
		case when is_success = 0 then concat(
			iif(is_failed = 1, N'Assertion failed: ', N'Unexpected exception: '),
			ltrim(message)) end as [failure_reason]
	from openjson(@results)
		with (display_name nvarchar(max),
			duration_millis int, is_success int, is_failed int, message nvarchar(max))
	order by duration_millis desc

	select main_schema as [schema], format(sum(convert(bigint, duration_millis)) / 1000.0, '#0.0') as [duration, s]
	from openjson(@results)
		with (main_schema nvarchar(max), duration_millis int)
	group by main_schema
	order by sum(convert(bigint, duration_millis)) desc

	set @log_message = concat(@selected_count, N' procedures selected. Planned cases: ', @planned_count,
		N', executed cases: ', @invocation_no, N'. Succeded: ', @vector_success,
		N', failed: ', @vector_failed, N', errors: ', @vector_errors)
	begin try
		exec @log_proc_name @message = @log_message, @severity = 'Info', @proc_id = @proc_id
	end try
	begin catch
		if @@trancount > 0 rollback;
		throw;
	end catch
	if @vector_failed + @vector_errors > 0
		exec test.throw @message = N'Parameterized test run failed; see result rows and completed-call logs.',
			@proc_id = @proc_id;
	return
end

declare
  @all int
, @failed int
, @errors int
, @succeded int
, @error_message nvarchar(max)
, @max_len_fail_test_name int
, @brln nvarchar(64) = '
'

select @max_len_fail_test_name = max(len(test_name))
from openjson(@results)
	with (test_name nvarchar(450), is_success int)
where is_success = 0

select @all = count(*)
	, @failed = sum(is_failed)
	, @errors = sum(is_error)
	, @succeded = sum(is_success)
	, @error_message = string_agg(
		case when is_success = 0 then
			concat(
				  test_name
				, replicate(' ', @max_len_fail_test_name - len(test_name))
				, ' | '
				, iif(is_failed = 1, 'FAILED', 'ERROR ')
				, ' | '
				, 'Line: ', case when line_no is null then '  N/A' else right(concat('     ', line_no), 5) end
				, ' | '
				, message
				)
		end
		, @brln
		)
from openjson(@results)
	with (test_name nvarchar(450), is_failed int, is_error int, is_success int, message nvarchar(max), line_no int)

set @log_message = concat(
	@all, ' tests of ', @available_count, ' executed. Succeded: ', @succeded, ', failed: ', @failed,', errors: ', @errors)

select isnull(r.display_name, N'') as [test]
	, format(r.duration_millis / 1000.0, '#0.0') as [duration, s]
	, iif(r.is_success = 1, 'PASS', 'FAIL') as [status]
	, case when r.is_success = 0 then concat(
		iif(r.is_failed = 1, N'Assertion failed: ', N'Unexpected exception: '),
		ltrim(r.message)) end as [failure_reason]
from openjson(@results)
	with (display_name nvarchar(128), duration_millis int, is_success int, is_failed int, message nvarchar(max)) as r
order by r.duration_millis desc

select r.main_schema as [schema]
	, format(sum(r.duration_millis) / 1000.0, '#0.0') as [duration, s]
from openjson(@results)
	with (main_schema nvarchar(128), duration_millis int) as r
group by r.main_schema
order by sum(r.duration_millis) desc

begin try
	exec @log_proc_name @message = @log_message
		, @severity = 'Info'
		, @proc_id = @proc_id
end try
begin catch
	if @@trancount > 0 rollback;
	throw;
end catch

if @error_message is not null
	exec test.throw @message = @error_message
	              , @proc_id = @proc_id

GO

