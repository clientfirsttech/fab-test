CREATE SCHEMA [test]
    AUTHORIZATION [dbo];


GO

EXECUTE sp_addextendedproperty @name = N'fab_test.t_test_commit', @value = N'5432fc4b557c25c8afa2276d3489607a4013742b', @level0type = N'SCHEMA', @level0name = N'test';


GO

EXECUTE sp_addextendedproperty @name = N'fab_test.t_test_sha256', @value = N'1f57638166d2bf5f539728d452300dad40646845edf212c574ad1d15dc060712', @level0type = N'SCHEMA', @level0name = N'test';


GO

