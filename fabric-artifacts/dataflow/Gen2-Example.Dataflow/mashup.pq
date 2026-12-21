[StagingDefinition = [Kind = "FastCopy"]]
section Section1;
[Description = "Domain for Azure DevOps Instance"]
shared AzureDevOpsBaseURL = "https://dev.azure.com/example/gen2-notebook-automated-testing-pattern-demo" meta [IsParameterQuery = true, IsParameterQueryRequired = true, Type = type text];
shared fnGetItem = let
    Source = (itemRelPath as text) as text =>
   let
   Params =
        [
            Headers = [#"Content-Type"="application/json"],
            RelativePath = itemRelPath
        ],
    //Get Pipeline Information
    WebSource = Web.Contents(AzureDevOpsBaseURL,Params),
    //Convert to Json
    Result = Text.FromBinary(WebSource)
in
Result,
  documentation = [
    Documentation.Name = "fnListItems",
    Documentation.Description = "Returns json results (text) of available repositores based on base url",
    Documentation.LongDescription
      = "This function calls the Azure DevOps Respositores API (https://learn.microsoft.com/en-us/rest/api/azure/devops/git/repositories/list?view=azure-devops-rest-7.2&tabs=HTTP)",
    Documentation.Category = "Azure DevOps",
    Documentation.Source = "https://github.com/kerski",
    Documentation.Version = "1",
    Documentation.Author = " John Kerski ",
    Documentation.Examples = {
      [Description = "  ", Code = "fnListItems() ", Result = " Text of JSON "]
    }
  ],
  Custom = Value.ReplaceType(Source, Value.ReplaceMetadata(Value.Type(Source), documentation))
in
  Custom;
shared fnListItems = let
    Source = (repositoryID as text, branch as text) as text =>
   let
   Params =
        [
            Headers = [#"Content-Type"="application/json"],
            RelativePath = "/_apis/git/repositories/" & repositoryID & "/items?recursionLevel=full&versionDescriptor.version=" & branch & "&api-version=7.2-preview.1"
        ],
    //Get Pipeline Information
    WebSource = Web.Contents(AzureDevOpsBaseURL,Params),
    //Convert to Json
    Result = Text.FromBinary(WebSource)
in
Result,
  documentation = [
    Documentation.Name = "fnListItems",
    Documentation.Description = "Returns json results (text) of available repositores based on base url",
    Documentation.LongDescription
      = "This function calls the Azure DevOps Respositores API (https://learn.microsoft.com/en-us/rest/api/azure/devops/git/repositories/list?view=azure-devops-rest-7.2&tabs=HTTP)",
    Documentation.Category = "Azure DevOps",
    Documentation.Source = "https://github.com/kerski",
    Documentation.Version = "1",
    Documentation.Author = " John Kerski ",
    Documentation.Examples = {
      [Description = "  ", Code = "fnListItems() ", Result = " Text of JSON "]
    }
  ],
  Custom = Value.ReplaceType(Source, Value.ReplaceMetadata(Value.Type(Source), documentation))
in
  Custom;
shared fnListRepositories = let
    Source = () as text =>
   let
   Params =
        [
            Headers = [#"Content-Type"="application/json"],
            RelativePath = "/_apis/git/repositories?api-version=7.2-preview.1"
        ],
    //Get Pipeline Information
    WebSource = Web.Contents(AzureDevOpsBaseURL,Params),
    //Convert to Json
    Result = Text.FromBinary(WebSource)
in
Result,
  documentation = [
    Documentation.Name = "fnGetRepositories",
    Documentation.Description = "Returns json results (text) of available repositores based on base url",
    Documentation.LongDescription
      = "This function calls the Azure DevOps Respositores API (https://learn.microsoft.com/en-us/rest/api/azure/devops/git/repositories/list?view=azure-devops-rest-7.2&tabs=HTTP)",
    Documentation.Category = "Azure DevOps",
    Documentation.Source = "https://github.com/kerski",
    Documentation.Version = "1",
    Documentation.Author = " John Kerski ",
    Documentation.Examples = {
      [Description = "  ", Code = "fnListRepositories() ", Result = " Text of JSON "]
    }
  ],
  Custom = Value.ReplaceType(Source, Value.ReplaceMetadata(Value.Type(Source), documentation))
in
  Custom;
shared Repositories = let
     // This code is calling the function fnListRepositories(). It assigns the result to the variable "Source". This function is typically used to fetch a list of repositories.
  Source = fnListRepositories(),
     // This line of code is parsing the JSON data contained in the 'Source' variable.
  #"Converted Source to JSON Document-2" = Json.Document(Source),
     // This code is converting the parsed JSON data into a table format.
  #"Created Table From Parsed JSON Records-3" = Table.FromRecords({#"Converted Source to JSON Document-2"}),
     // This code is removing the column named "count" from a previously converted table, referenced as "Converted to table".
  #"Removed Count Column from Table-4" = Table.RemoveColumns(#"Created Table From Parsed JSON Records-3", {"count"}),
     // This code takes a table where columns have been previously removed, and expands the list column titled "value", converting each list in the cell to separate rows.
  #"Expanded List Column in Table-5" = Table.ExpandListColumn(#"Removed Count Column from Table-4", "value"),
     // This line of code is expanding the "value" record column in the "Expanded value" table into separate "id" and "name" fields, and naming these new fields "Repository ID" and "Repository Name".
  #"Expanded Record Column Values-6" = Table.ExpandRecordColumn(#"Expanded List Column in Table-5", "value", {"id", "name"}, {"Repository ID", "Repository Name"}),
     // This code is transforming the data types of the "Repository ID" and "Repository Name" columns in the table named #"Expanded Record Column Values-6" to text.
  #"Transformed Repository ID and Name to Text Type-7" = Table.TransformColumnTypes(#"Expanded Record Column Values-6", {{"Repository ID", type text}, {"Repository Name", type text}})
in
  #"Transformed Repository ID and Name to Text Type-7";
shared #"Repository ID" = let
     // This code assigns the "Repositories" data to the variable "Source".
  #"Loaded Repositories-1" = Repositories,
     // This line of code is extracting the 'Repository ID' from the first record (index 0) in the 'Source' table or list.
  #"Retrieved First Repository ID-2" = #"Loaded Repositories-1"{0}[Repository ID]
in
  #"Retrieved First Repository ID-2";
shared GitItems = let
     // This code assigns the "Repositories" data to the variable "Source".
  #"Loaded Repositories-1" = Repositories,
     // This code is adding a new column called "Invoked custom function" to the source table. This column is filled by invoking the custom function 'fnListItems' with parameters taken from each row's 'Repository ID' and a string 'main'. The data type of this new column is then set to text.
  #"Added and Transformed Custom Function Column-2" = Table.TransformColumnTypes(Table.AddColumn(#"Loaded Repositories-1", "Invoked custom function", each fnListItems([Repository ID], "main")), {{"Invoked custom function", type text}}),
     // This code is transforming a column in the "Invoked custom function" table by parsing JSON within each row of the column. It keeps the original data type of each entry.
  #"Transformed Columns to JSON Document-3" = Table.TransformColumns(#"Added and Transformed Custom Function Column-2", {{"Invoked custom function", each Json.Document(_), type any}}),
     // This line of code expands the record column labeled "Invoked custom function" in the "Parsed JSON" table, pulling out the "value" field from the record and placing it in a newly created column called "value".
  #"Expanded Record Column From Parsed JSON-4" = Table.ExpandRecordColumn(#"Transformed Columns to JSON Document-3", "Invoked custom function", {"value"}, {"value"}),
     // This piece of code is expanding the list column titled "value" from the table resulting from "Expanded Invoked custom function" operation. It unfolds nested lists into separate rows.
  #"Expanded List Column in Custom Function-5" = Table.ExpandListColumn(#"Expanded Record Column From Parsed JSON-4", "value"),
     // This code is expanding the 'value' record column in the 'Expanded value' table. It uncovers nested information such as the 'objectId', 'gitObjectType', 'commitId', 'path', 'isFolder', and 'url', making them separate columns in the table.
  #"Expanded Record Columns for Object Details-6" = Table.ExpandRecordColumn(#"Expanded List Column in Custom Function-5", "value", {"objectId", "gitObjectType", "commitId", "path", "isFolder", "url"}, {"objectId", "gitObjectType", "commitId", "path", "isFolder", "url"})
in
  #"Expanded Record Columns for Object Details-6";
shared #"Environment Config" = let
     // This line of code is assigning the contents of 'GitItems' to the variable 'Source'.
  #"Loaded Git Items-1" = GitItems,
     // This code is filtering rows from the table "#Source". It selects only the rows where the 'path' column is equal to "/.pbixproj.json".
  #"Selected Rows With Specific Path-2" = Table.SelectRows(#"Loaded Git Items-1", each ([path] = "/.pbixproj.json")),
     // This code is replacing any instance of 'AzureDevOpsBaseURL' found in the 'url' column of the table named 'Filtered rows 2' with an empty string.
  #"Replaced AzureDevOpsBaseURL with Empty String in URL-3" = Table.ReplaceValue(#"Selected Rows With Specific Path-2", AzureDevOpsBaseURL, "", Replacer.ReplaceText, {"url"}),
     // This piece of code is adding a new column to the table with the 'Invoked custom function', by transforming the 'url' from each row using the 'fnGetItem' function. Then, it is converting the data type of this new column to text.
  #"Added and Transformed Column Type in Table-4" = Table.TransformColumnTypes(Table.AddColumn(#"Replaced AzureDevOpsBaseURL with Empty String in URL-3", "Invoked custom function", each fnGetItem([url])), {{"Invoked custom function", type text}}),
     // This code is removing all other columns from the table except for the one named "Invoked custom function".
  #"Selected Columns from Invoked Custom Function-5" = Table.SelectColumns(#"Added and Transformed Column Type in Table-4", {"Invoked custom function"}),
     // This code is transforming the "Invoked custom function" column in the "Removed other columns" table by parsing the data as a JSON document.
  #"Transformed and Documented JSON Columns-6" = Table.TransformColumns(#"Selected Columns from Invoked Custom Function-5", {{"Invoked custom function", each Json.Document(_), type any}}),
     // This code is selecting the first record (index 0) in the 'Invoked custom function' field from the 'Parsed JSON' table for further processing.
  #"Invoked Custom Function from Parsed JSON-7" = #"Transformed and Documented JSON Columns-6"{0}[Invoked custom function],
     // This line of code is accessing the 'environments' column from the '#"Invoked Custom Function from Parsed JSON-7"' table and storing the result in a new variable named "#"Invoked Custom Function from Parsed JSON-7" 1".
  #"Invoked Custom Function from Parsed JSON-8" = #"Invoked Custom Function from Parsed JSON-7"[environments],
     // This code converts the list generated from the "#"Invoked Custom Function from Parsed JSON-7" 1" query into a table, without any additional adjustments. Errors are returned if there are extra values that don't fit the table structure.
  #"Converted Navigation List to Table-9" = Table.FromList(#"Invoked Custom Function from Parsed JSON-8", Splitter.SplitByNothing(), null, null, ExtraValues.Error),
     // This code is expanding the "Column1" from the table obtained from the "Converted to table" operation. It extracts the "workspace" and "branch" field values present within Column1 into two new columns distinctly named "workspace" and "branch" respectively.
  #"Expanded Record Column in Table-10" = Table.ExpandRecordColumn(#"Converted Navigation List to Table-9", "Column1", {"workspace", "branch"}, {"workspace", "branch"}),
     // This code is renaming columns in a table. Specifically, the column labelled "workspace" is being renamed to "Workspace GUID" and the column labelled "branch" is now "Azure DevOps Branch Name".
  #"Renamed Columns In Expanded Table-11" = Table.RenameColumns(#"Expanded Record Column in Table-10", {{"workspace", "Workspace GUID"}, {"branch", "Azure DevOps Branch Name"}}),
     // This code is transforming the data types of columns "Workspace GUID" and "Azure DevOps Branch Name" to text in the table named "Renamed columns" and assigning the resulting table to the variable "Changed column type".
  #"Transformed Column Types to Text-12" = Table.TransformColumnTypes(#"Renamed Columns In Expanded Table-11", {{"Workspace GUID", type text}, {"Azure DevOps Branch Name", type text}})
in
  #"Transformed Column Types to Text-12";
shared DAXQueries = let
     // This line of code is setting the variable "Source" equal to the value of "Environment Config", essentially assigning data from the specified environment to the variable.
  #"Configured Environment-1" = #"Environment Config",
     // This code is adding a new column named "Repository ID" to the table titled "Source". It then transforms the data type of this new column to text.
  #"Added and Transformed Repository ID Column Type to Text-2" = Table.TransformColumnTypes(Table.AddColumn(#"Configured Environment-1", "Repository ID", each #"Repository ID"), {{"Repository ID", type text}}),
     // This code is adding a new column named "Since Date Parameter" to the existing table under "Added Repository ID". It then populates this new column with the current system date/time minus a duration of 15 days and 5 hours. After, the code sets the column type to datetime.
  #"Added Since Date Parameter Column and Transformed Data Type-3" = Table.TransformColumnTypes(Table.AddColumn(#"Added and Transformed Repository ID Column Type to Text-2", "Since Date Parameter", each DateTime.LocalNow() - #duration(15, 5, 0, 0)), {{"Since Date Parameter", type datetime}}),
     // The code is transforming the column types of the newly added column called 'Invoked custom function' in the table. It uses a custom function (fnGetCommits) to gather commits for each repository ID, Azure DevOps Branch Name, and Since Date Parameter. The transformed column has text type data.
  #"Transformed Column Types After Adding Custom Function-4" = Table.TransformColumnTypes(Table.AddColumn(#"Added Since Date Parameter Column and Transformed Data Type-3", "Invoked custom function", each fnGetCommits([Repository ID], [Azure DevOps Branch Name], [Since Date Parameter])), {{"Invoked custom function", type text}}),
     // This code replaces any error values encountered in the 'Invoked custom function' column of the table with a specified json string representing an empty count and value.
  #"Replaced Error Values in Custom Function Invocation-5" = Table.ReplaceErrorValues(#"Transformed Column Types After Adding Custom Function-4", {{"Invoked custom function", "{""count"":0,""value"":[]}"}}),
     // This code is transforming the "Invoked custom function" column of the "Replaced errors" table by applying the Json.Document function to each row, thus parsing the JSON data contained in that column.
  #"Transformed Columns Into JSON Document-6" = Table.TransformColumns(#"Replaced Error Values in Custom Function Invocation-5", {{"Invoked custom function", each Json.Document(_), type any}}),
     // This line of code expands the record column labeled "Invoked custom function" in the "Parsed JSON" table, pulling out the "value" field from the record and placing it in a newly created column called "value".
  #"Expanded Record Column From Parsed JSON-7" = Table.ExpandRecordColumn(#"Transformed Columns Into JSON Document-6", "Invoked custom function", {"value"}, {"value"}),
     // This piece of code is expanding the list column titled "value" from the table resulting from "Expanded Invoked custom function" operation. It unfolds nested lists into separate rows.
  #"Expanded List Column in Custom Function-8" = Table.ExpandListColumn(#"Expanded Record Column From Parsed JSON-7", "value"),
     // This code selects rows from the "Expanded value" table where the "value" column is not null and is not an empty string.
  #"Filtered Empty and Null Values-9" = Table.SelectRows(#"Expanded List Column in Custom Function-8", each [value] <> null and [value] <> ""),
     // This code is expanding the "value" column in the "Filtered rows" table to include "commitId" and "committer" fields. The new fields are named "Commit ID" and "committer" respectively.
  #"Expanded Record Column for Commit Details-10" = Table.ExpandRecordColumn(#"Filtered Empty and Null Values-9", "value", {"commitId", "committer"}, {"Commit ID", "committer"}),
     // This code is expanding the "committer" record column in the "Expanded value 3" table to include the "date" field, which is then renamed as "Timestamp".
  #"Expanded Committer Column to Date-11" = Table.ExpandRecordColumn(#"Expanded Record Column for Commit Details-10", "committer", {"date"}, {"Timestamp"}),
     // This piece of code is transforming the data type of the "Timestamp" column in the "Expanded committer" table to datetimezone.
  #"Transformed Column Type to Datetimezone-12" = Table.TransformColumnTypes(#"Expanded Committer Column to Date-11", {{"Timestamp", type datetimezone}}),
     // This code is transforming the column type of the column named 'Timestamp' from any existing type to the 'datetime' type in the data table named 'Changed column type'.
  #"Changed Timestamp to Datetime Type-13" = Table.TransformColumnTypes(#"Transformed Column Type to Datetimezone-12", {{"Timestamp", type datetime}}),
     // This piece of code is adding a new column, "Invoked custom function", to the table "Changed column type 1". It uses a custom function 'fnGetItemsByCommitID' to provide values for each row of the new column based on "Repository ID" and "Commit ID" values. After the column is added, the data type of the column is changed to text.
  #"Added and Transformed Column in Table-14" = Table.TransformColumnTypes(Table.AddColumn(#"Changed Timestamp to Datetime Type-13", "Invoked custom function", each fnGetItemsByCommitID([Repository ID], [Commit ID])), {{"Invoked custom function", type text}}),
     // This code is removing rows from the table "Invoked custom function 1" that contain errors in the "Invoked custom function" column.
  #"Removed Rows With Errors From Custom Function-15" = Table.RemoveRowsWithErrors(#"Added and Transformed Column in Table-14", {"Invoked custom function"}),
     // This code transforms the "Invoked custom function" column of the "Removed errors" table by parsing its content as JSON. Each value in the column is converted to a JSON document.
  #"Transformed Columns to JSON Document-16" = Table.TransformColumns(#"Removed Rows With Errors From Custom Function-15", {{"Invoked custom function", each Json.Document(_), type any}}),
     // This code is expanding the "Invoked custom function" column in the "Parsed JSON 1" table into a new column named "value". This is done by extracting the "value" field from the records of the "Invoked custom function" column.
  #"Expanded Record Column in Table-17" = Table.ExpandRecordColumn(#"Transformed Columns to JSON Document-16", "Invoked custom function", {"value"}, {"value"}),
     // This code is expanding the "value" column from the table "Expanded Invoked custom function 1". This operation splits lists of values in cells into multiple rows, creating a larger table.
  #"Expanded List Column From Custom Function-18" = Table.ExpandListColumn(#"Expanded Record Column in Table-17", "value"),
     // This code is expanding the "value" record column from the previous table "Expanded value 1.1". It then populates new columns related to an object's identifiers, type, commit id, path, whether it's a folder, and its URL.
  #"Expanded Record Column Details in Table-19" = Table.ExpandRecordColumn(#"Expanded List Column From Custom Function-18", "value", {"objectId", "gitObjectType", "commitId", "path", "isFolder", "url"}, {"objectId", "gitObjectType", "commitId", "path", "isFolder", "url"}),
     // This code is using the Table.RenameColumns function to rename the "path" column in the "Expanded value 2" table to "Path".
  #"Renamed Column in Table-20" = Table.RenameColumns(#"Expanded Record Column Details in Table-19", {{"path", "Path"}}),
     // This code is filtering rows from the table with renamed columns where the 'Path' column contains the string "/DAXQueries/".
  #"Selected Rows Containing DAX Queries Path-21" = Table.SelectRows(#"Renamed Column in Table-20", each Text.Contains([Path], "/DAXQueries/")),
     // This code is applying a filter to a table, selecting only the rows where the 'Path' column ends with the extension ".dax".
  #"Selected Rows With DAX Extension-22" = Table.SelectRows(#"Selected Rows Containing DAX Queries Path-21", each Text.EndsWith([Path], ".dax")),
     // This code is splitting the "Path" column of a filtered and type-transformed table into two new columns. The split occurs wherever the delimiter ".Dataset" is found in the original "Path" column.
  #"Split and Transformed Path Column-23" = Table.SplitColumn(Table.TransformColumnTypes(#"Selected Rows With DAX Extension-22", {{"Path", type text}}), "Path", Splitter.SplitTextByDelimiter(".Dataset"), {"Path.1", "Path.2"}),
     // This code is renaming two columns in a table. The previous names are "Path.1" and "url", which are being changed to "Dataset Name" and "URL" respectively.
  #"Columns Renamed in Table-24" = Table.RenameColumns(#"Split and Transformed Path Column-23", {{"Path.1", "Dataset Name"}, {"url", "URL"}}),
     // This piece of code is replacing all occurrences of the forward slash "/" with an empty string "" in the column 'Dataset Name' from the table 'Renamed columns 2'.
  #"Replaced Slash in Dataset Name Column-25" = Table.ReplaceValue(#"Columns Renamed in Table-24", "/", "", Replacer.ReplaceText, {"Dataset Name"}),
     // This code is renaming two columns in a table. Specifically, it's updating "Path.2" to "Dataset Sub Folder Path" and "objectId" to "Object ID".
  #"Columns Renamed In Table-26" = Table.RenameColumns(#"Replaced Slash in Dataset Name Column-25", {{"Path.2", "Dataset Sub Folder Path"}, {"objectId", "Object ID"}}),
     // This code is adding a new column named 'Is File For Continuous Integration'. The values in this column are determined by checking if 'Tests.dax' exists in the 'Dataset Sub Folder Path' column of the table. It then transforms the column type to 'logical'.
  #"Added and Transformed Continuous Integration Column-27" = Table.TransformColumnTypes(Table.AddColumn(#"Columns Renamed In Table-26", "Is File For Continuous Integration", each Text.Contains([Dataset Sub Folder Path], "Tests.dax")), {{"Is File For Continuous Integration", type logical}}),
     // This code is transforming the data types of the "Commit ID", "URL", and "Object ID" columns in the "Added custom 1.1" table to text.
  #"Transformed Column Types to Text-28" = Table.TransformColumnTypes(#"Added and Transformed Continuous Integration Column-27", {{"Commit ID", type text}, {"URL", type text}, {"Object ID", type text}}),
     // This piece of code is selecting only necessary columns from the 'Transform columns' table. The columns selected are "Workspace GUID", "Azure DevOps Branch Name", "Repository ID", "Commit ID", "Object ID", "Dataset Name", "Dataset Sub Folder Path", "URL", "Is File For Continuous Integration", and "Timestamp".
  #"Selected Specific Columns from Transformed Table-29" = Table.SelectColumns(#"Transformed Column Types to Text-28", {"Workspace GUID", "Azure DevOps Branch Name", "Repository ID", "Commit ID", "Object ID","Dataset Name", "Dataset Sub Folder Path", "URL", "Is File For Continuous Integration", "Timestamp"}),
     // This code is replacing all instances of 'AzureDevOpsBaseURL' found in the 'URL' column of the 'Removed other columns' table with an empty string, thereby essentially deleting it. The outcome is stored in a new table called 'Replaced value'.
  #"Replaced AzureDevOpsBaseURL with Empty String in URL Column-30" = Table.ReplaceValue(#"Selected Specific Columns from Transformed Table-29", AzureDevOpsBaseURL, "", Replacer.ReplaceText, {"URL"}),
     // This code is invoking a custom function (fnGetItem) on the 'URL' column of a previously processed table (#"Replaced AzureDevOpsBaseURL with Empty String in URL Column-30"). The output of the function is added to the table as a new column called 'DAX Queries'. After that, the type of this new column is transformed into 'text'.
  #"Transformed Column Type After Adding DAX Query Column-31" = Table.TransformColumnTypes(Table.AddColumn(#"Replaced AzureDevOpsBaseURL with Empty String in URL Column-30", "DAX Queries", each fnGetItem([URL])), {{"DAX Queries", type text}}),
     // This code is adding a new column 'Concatenated Key' to the table. This new column is a concatenation of the columns 'Repository ID', 'Commit ID', 'Object ID', 'Azure DevOps Branch Name', and 'Timestamp' (in a specific format). After that, it is transforming the 'Concatenated Key' column type to text.
  #"Created Concatenated Key Column with Transformed Types-32" = Table.TransformColumnTypes(Table.AddColumn(#"Transformed Column Type After Adding DAX Query Column-31", "Concatenated Key", each [Repository ID] & "|" & [Commit ID] & "|" & [Object ID] & "|" & [Azure DevOps Branch Name] & "|" & DateTime.ToText([Timestamp],[Format="yyyy-MM-dd'T'HH:mm:ss'Z'"])), {{"Concatenated Key", type text}})
in
  #"Created Concatenated Key Column with Transformed Types-32";
shared fnGetCommits = let
    Source = (repositoryID as text, branch as text, sinceDate as datetime) as text =>
   let
   FromDate = DateTime.ToText(sinceDate, [Format="dd MMM yyyy HH:mm tt"]),
   Params =
        [
            Headers = [#"Content-Type"="application/json"],
            RelativePath = "/_apis/git/repositories/" & repositoryID & "/commits?searchCriteria.itemVersion.version=" & branch & "&searchCriteria.fromDate=" & FromDate & "&api-version=7.2-preview.1"
        ],
    //Get Pipeline Information
    WebSource = Web.Contents(AzureDevOpsBaseURL,Params),
    //Convert to Json
    Result = Text.FromBinary(WebSource)
in
Result,
  documentation = [
    Documentation.Name = "fnGetCommits",
    Documentation.Description = "Returns json results (text) of available repositores based on base url",
    Documentation.LongDescription
      = "This function calls the Azure DevOps Respositores API (https://learn.microsoft.com/en-us/rest/api/azure/devops/git/repositories/list?view=azure-devops-rest-7.2&tabs=HTTP)",
    Documentation.Category = "Azure DevOps",
    Documentation.Source = "https://github.com/kerski",
    Documentation.Version = "1",
    Documentation.Author = " John Kerski ",
    Documentation.Examples = {
      [Description = "  ", Code = "fnListItems() ", Result = " Text of JSON "]
    }
  ],
  Custom = Value.ReplaceType(Source, Value.ReplaceMetadata(Value.Type(Source), documentation))
in
  Custom;
shared fnGetItemsByCommitID = let
    Source = (repositoryID as text, commitID as text) as text =>
   let
   Params =
        [
            Headers = [#"Content-Type"="application/json"],
            RelativePath = "/_apis/git/repositories/" & repositoryID & "/items?recursionLevel=full&versionDescriptor.versionType=Commit&versionDescriptor.version=" & commitID & "&api-version=7.2-preview.1"
        ],
    //Get Pipeline Information
    WebSource = Web.Contents(AzureDevOpsBaseURL,Params),
    //Convert to Json
    Result = Text.FromBinary(WebSource)
in
Result,
  documentation = [
    Documentation.Name = "fnGetItemsByCommitID",
    Documentation.Description = "Returns json results (text) of available repositores based on base url",
    Documentation.LongDescription
      = "This function calls the Azure DevOps Respositores API (https://learn.microsoft.com/en-us/rest/api/azure/devops/git/repositories/list?view=azure-devops-rest-7.2&tabs=HTTP)",
    Documentation.Category = "Azure DevOps",
    Documentation.Source = "https://github.com/kerski",
    Documentation.Version = "1",
    Documentation.Author = " John Kerski ",
    Documentation.Examples = {
      [Description = "  ", Code = "fnListItems() ", Result = " Text of JSON "]
    }
  ],
  Custom = Value.ReplaceType(Source, Value.ReplaceMetadata(Value.Type(Source), documentation))
in
  Custom;
