CREATE SCHEMA [test]
    AUTHORIZATION [dbo];


GO

EXECUTE sp_addextendedproperty @name = N'fab_test.t_test_commit', @value = N'5abb096b02f4f6599a4438d6e48a69f5aef52ddc', @level0type = N'SCHEMA', @level0name = N'test';


GO

EXECUTE sp_addextendedproperty @name = N'fab_test.t_test_sha256', @value = N'50dd535acac2d1efb693d1188be08719874d240cd11c4a98138401b9a3391b1d', @level0type = N'SCHEMA', @level0name = N'test';


GO

