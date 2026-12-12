-- ============================================================================
-- 02_create_etl_logging_and_staging.sql
-- Creates ETL audit/logging tables and standardized staging tables in dw_nadine
-- ============================================================================
USE dw_nadine;
GO
SET NOCOUNT ON;

-- 1. ETL Audit & Error Logging Tables
IF OBJECT_ID('dbo.ETL_Execution_Log', 'U') IS NULL
CREATE TABLE dbo.ETL_Execution_Log (
    LogId         BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    BatchId       UNIQUEIDENTIFIER     NOT NULL DEFAULT NEWID(),
    PackageName   NVARCHAR(150)        NOT NULL,
    TaskName      NVARCHAR(200)        NOT NULL,
    TargetTable   NVARCHAR(150)        NULL,
    StartTime     DATETIME2(0)         NOT NULL DEFAULT GETDATE(),
    EndTime       DATETIME2(0)         NULL,
    Status        NVARCHAR(30)         NOT NULL DEFAULT N'RUNNING',
    RowsRead      INT                  NULL,
    RowsInserted  INT                  NULL,
    RowsUpdated   INT                  NULL,
    RowsRejected  INT                  NULL,
    Notes         NVARCHAR(1000)       NULL
);
GO

IF OBJECT_ID('dbo.ETL_Rejected_Records', 'U') IS NULL
CREATE TABLE dbo.ETL_Rejected_Records (
    RejectId      BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    BatchId       UNIQUEIDENTIFIER     NULL,
    PackageName   NVARCHAR(150)        NOT NULL,
    SourceStage   NVARCHAR(150)        NOT NULL,
    BusinessKey   NVARCHAR(200)        NULL,
    RejectReason  NVARCHAR(500)        NOT NULL,
    RawPayload    NVARCHAR(2000)       NULL,
    RejectedAt    DATETIME2(0)         NOT NULL DEFAULT GETDATE()
);
GO

-- 2. Standardized Staging Tables (populated cleanly by 1_Staging_Load.dtsx)
IF OBJECT_ID('dbo.stg_clients', 'U') IS NOT NULL DROP TABLE dbo.stg_clients;
CREATE TABLE dbo.stg_clients (
    Code                 NVARCHAR(100)  NULL,
    Nom                  NVARCHAR(500)  NULL,
    Adresse              NVARCHAR(500)  NULL,
    Code_postal          NVARCHAR(50)   NULL,
    Ville                NVARCHAR(200)  NULL,
    Pays                 NVARCHAR(200)  NULL,
    E_Mail               NVARCHAR(300)  NULL,
    Site_Web             NVARCHAR(300)  NULL,
    Solde                NVARCHAR(100)  NULL,
    Solde_initial        NVARCHAR(100)  NULL,
    Registre_de_commerce NVARCHAR(200)  NULL,
    DateImport           DATETIME2(0)   NOT NULL DEFAULT GETDATE()
);

IF OBJECT_ID('dbo.stg_region', 'U') IS NOT NULL DROP TABLE dbo.stg_region;
CREATE TABLE dbo.stg_region (
    RegionKey       INT            NULL,
    Ville           NVARCHAR(150)  NULL,
    CodeDepartement NVARCHAR(10)   NULL,
    Departement     NVARCHAR(150)  NULL,
    Region          NVARCHAR(150)  NULL,
    Pays            NVARCHAR(150)  NULL,
    Latitude        DECIMAL(9,4)   NULL,
    Longitude       DECIMAL(9,4)   NULL,
    HasClients      BIT            NULL,
    DateImport      DATETIME2(0)   NOT NULL DEFAULT GETDATE()
);

IF OBJECT_ID('dbo.stg_produits', 'U') IS NOT NULL DROP TABLE dbo.stg_produits;
CREATE TABLE dbo.stg_produits (
    Code                     NVARCHAR(200)  NULL,
    Libell                   NVARCHAR(500)  NULL,
    Libell__ticket_de_caisse NVARCHAR(500)  NULL,
    Famille                  NVARCHAR(255)  NULL,
    Marque                   NVARCHAR(255)  NULL,
    Prix_d_achat_HT          NVARCHAR(100)  NULL,
    Prix_de_vente_HT         NVARCHAR(100)  NULL,
    Tva                      NVARCHAR(100)  NULL,
    Prix_de_vente_TTC        NVARCHAR(100)  NULL,
    Quantit                  NVARCHAR(100)  NULL,
    Poids__Kg                NVARCHAR(100)  NULL,
    Unit                     NVARCHAR(100)  NULL,
    D_signation              NVARCHAR(500)  NULL,
    Observations             NVARCHAR(1000) NULL,
    Quantit__d_Alerte        NVARCHAR(100)  NULL,
    DateImport               DATETIME2(0)   NOT NULL DEFAULT GETDATE()
);

IF OBJECT_ID('dbo.stg_product_brands', 'U') IS NOT NULL DROP TABLE dbo.stg_product_brands;
CREATE TABLE dbo.stg_product_brands (
    Id         INT            NULL,
    BrandName  NVARCHAR(255)  NULL,
    DateImport DATETIME2(0)   NOT NULL DEFAULT GETDATE()
);

IF OBJECT_ID('dbo.stg_document_types', 'U') IS NOT NULL DROP TABLE dbo.stg_document_types;
CREATE TABLE dbo.stg_document_types (
    Id               INT            NULL,
    Name             NVARCHAR(150)  NULL,
    Label            NVARCHAR(255)  NULL,
    IconPath         NVARCHAR(300)  NULL,
    ReportBottomMsg  NVARCHAR(1000) NULL,
    CanValidate      NVARCHAR(20)   NULL,
    CanCreate        NVARCHAR(20)   NULL,
    StockFactor      INT            NULL,
    AllowBlackStock  NVARCHAR(20)   NULL,
    IsSellType       NVARCHAR(20)   NULL,
    IsPayable        NVARCHAR(20)   NULL,
    PayementPriority INT            NULL,
    StockPriority    INT            NULL,
    IsRefund         NVARCHAR(20)   NULL,
    IsDeliverable    NVARCHAR(20)   NULL,
    IsEnabled        NVARCHAR(20)   NULL,
    DateImport       DATETIME2(0)   NOT NULL DEFAULT GETDATE()
);

IF OBJECT_ID('dbo.stg_documents', 'U') IS NOT NULL DROP TABLE dbo.stg_documents;
CREATE TABLE dbo.stg_documents (
    Id                  INT            NULL,
    DocumentNumber      NVARCHAR(100)  NULL,
    DocumentDate        NVARCHAR(50)   NULL,
    State               INT            NULL,
    TotalHt             NVARCHAR(50)   NULL,
    TotalNetHt          NVARCHAR(50)   NULL,
    DiscountPercentage  NVARCHAR(50)   NULL,
    TotalTva            NVARCHAR(50)   NULL,
    TotalTtc            NVARCHAR(50)   NULL,
    Timbre              NVARCHAR(50)   NULL,
    FinalPrice          NVARCHAR(50)   NULL,
    IsDelivered         NVARCHAR(20)   NULL,
    Observation         NVARCHAR(1000) NULL,
    DocumentType_Id     INT            NULL,
    Transaction_Id      INT            NULL,
    PaymentMode_Id      NVARCHAR(50)   NULL,
    ProductPriceName_Id NVARCHAR(50)   NULL,
    DefaultStock_Id     NVARCHAR(50)   NULL,
    UserComment         NVARCHAR(1000) NULL,
    Attachments_Id      NVARCHAR(50)   NULL,
    DiscountAmount      NVARCHAR(50)   NULL,
    TotalDiscount       NVARCHAR(50)   NULL,
    IncludedTaxes       NVARCHAR(50)   NULL,
    TotalTaxes          NVARCHAR(50)   NULL,
    TotalExtraTaxes     NVARCHAR(50)   NULL,
    CreatedDate         NVARCHAR(50)   NULL,
    CreatedBy           NVARCHAR(50)   NULL,
    ModifiedDate        NVARCHAR(50)   NULL,
    ModifiedBy          NVARCHAR(50)   NULL,
    ValidatedDate       NVARCHAR(50)   NULL,
    ValidatedBy         NVARCHAR(50)   NULL,
    Extra               NVARCHAR(500)  NULL,
    TotalRetenueSurHt   NVARCHAR(50)   NULL,
    TotalRetenueSurTva  NVARCHAR(50)   NULL,
    TotalRetenueSurTtc  NVARCHAR(50)   NULL,
    DateImport          DATETIME2(0)   NOT NULL DEFAULT GETDATE()
);

IF OBJECT_ID('dbo.stg_document_items', 'U') IS NOT NULL DROP TABLE dbo.stg_document_items;
CREATE TABLE dbo.stg_document_items (
    Id                      INT            NULL,
    DisplayOrder            INT            NULL,
    Description             NVARCHAR(1000) NULL,
    Quantity                NVARCHAR(50)   NULL,
    PrixHt                  NVARCHAR(50)   NULL,
    Tva                     NVARCHAR(50)   NULL,
    PrixTotalHt             NVARCHAR(50)   NULL,
    PrixTotalTtc            NVARCHAR(50)   NULL,
    DiscountPourcentage     NVARCHAR(50)   NULL,
    DiscountAmount          NVARCHAR(50)   NULL,
    Document_Id             INT            NULL,
    ProductStock_Id         NVARCHAR(50)   NULL,
    ProductPackage_Id       NVARCHAR(50)   NULL,
    TotalTva                NVARCHAR(50)   NULL,
    IncludedTaxes           NVARCHAR(50)   NULL,
    TotalTaxes              NVARCHAR(50)   NULL,
    SumPrixNetHt            NVARCHAR(50)   NULL,
    SumQuantityUnit         NVARCHAR(50)   NULL,
    SumDiscountTotal        NVARCHAR(50)   NULL,
    SumPrixTotalHt          NVARCHAR(50)   NULL,
    SumTotalTva             NVARCHAR(50)   NULL,
    SumIncludedTaxes        NVARCHAR(50)   NULL,
    SumTotalTaxes           NVARCHAR(50)   NULL,
    SumPrixTotalTtc         NVARCHAR(50)   NULL,
    PrixTtc                 NVARCHAR(50)   NULL,
    ForcedPrixTtc           NVARCHAR(50)   NULL,
    SumPrixNetTtc           NVARCHAR(50)   NULL,
    Extra                   NVARCHAR(500)  NULL,
    PrixTvc                 NVARCHAR(50)   NULL,
    ProductStockLocation_Id NVARCHAR(50)   NULL,
    BenTaxCategory_Id       NVARCHAR(50)   NULL,
    NerTaxCategory_Id       NVARCHAR(50)   NULL,
    TtcDiscountPercentage   NVARCHAR(50)   NULL,
    TtcDiscountAmount       NVARCHAR(50)   NULL,
    DateImport              DATETIME2(0)   NOT NULL DEFAULT GETDATE()
);

IF OBJECT_ID('dbo.stg_transactions', 'U') IS NOT NULL DROP TABLE dbo.stg_transactions;
CREATE TABLE dbo.stg_transactions (
    Id                 INT           NULL,
    IsPayed            NVARCHAR(20)  NULL,
    PayedAmount        NVARCHAR(50)  NULL,
    IsDestocked        NVARCHAR(20)  NULL,
    IsRestocked        NVARCHAR(20)  NULL,
    Company_Id         NVARCHAR(50)  NULL,
    PaymentDocument_Id NVARCHAR(50)  NULL,
    RefundDocument_Id  NVARCHAR(50)  NULL,
    DestockDocument_Id NVARCHAR(50)  NULL,
    RestockDocument_Id NVARCHAR(50)  NULL,
    BillingAddressId   NVARCHAR(50)  NULL,
    ShippingAddressId  NVARCHAR(50)  NULL,
    DateImport         DATETIME2(0)  NOT NULL DEFAULT GETDATE()
);

IF OBJECT_ID('dbo.stg_transaction_payments', 'U') IS NOT NULL DROP TABLE dbo.stg_transaction_payments;
CREATE TABLE dbo.stg_transaction_payments (
    Id             INT          NULL,
    Amount         NVARCHAR(50) NULL,
    Transaction_Id INT          NULL,
    Payment_Id     INT          NULL,
    DateImport     DATETIME2(0) NOT NULL DEFAULT GETDATE()
);

IF OBJECT_ID('dbo.stg_payments', 'U') IS NOT NULL DROP TABLE dbo.stg_payments;
CREATE TABLE dbo.stg_payments (
    Id             INT            NULL,
    Amount         NVARCHAR(50)   NULL,
    UsedAmount     NVARCHAR(50)   NULL,
    PaymentDate    NVARCHAR(50)   NULL,
    Description    NVARCHAR(500)  NULL,
    Company_Id     NVARCHAR(50)   NULL,
    PaymentMode_Id NVARCHAR(50)   NULL,
    Reference      NVARCHAR(255)  NULL,
    Extra          NVARCHAR(500)  NULL,
    DateImport     DATETIME2(0)   NOT NULL DEFAULT GETDATE()
);

IF OBJECT_ID('dbo.stg_payments_list', 'U') IS NOT NULL DROP TABLE dbo.stg_payments_list;
CREATE TABLE dbo.stg_payments_list (
    Id                INT            NULL,
    IsRemoved         NVARCHAR(20)   NULL,
    Company_Id        NVARCHAR(50)   NULL,
    Amount            NVARCHAR(50)   NULL,
    PaymentDate       NVARCHAR(50)   NULL,
    Reference         NVARCHAR(255)  NULL,
    Description       NVARCHAR(500)  NULL,
    PaymentMode_Id    NVARCHAR(50)   NULL,
    PaymentMethodName NVARCHAR(150)  NULL,
    Extra             NVARCHAR(500)  NULL,
    DateImport        DATETIME2(0)   NOT NULL DEFAULT GETDATE()
);

IF OBJECT_ID('dbo.stg_caisse_operations', 'U') IS NOT NULL DROP TABLE dbo.stg_caisse_operations;
CREATE TABLE dbo.stg_caisse_operations (
    Id                NVARCHAR(100) NULL,
    CaisseId          NVARCHAR(100) NULL,
    TransactionId     NVARCHAR(100) NULL,
    AddedAtUtc        NVARCHAR(50)  NULL,
    CancelledAtUtc    NVARCHAR(50)  NULL,
    AddedByUserId     NVARCHAR(50)  NULL,
    CancelledByUserId NVARCHAR(50)  NULL,
    Amount            NVARCHAR(50)  NULL,
    Status            NVARCHAR(50)  NULL,
    DepositId         NVARCHAR(100) NULL,
    WithdrawalId      NVARCHAR(100) NULL,
    PaymentId         NVARCHAR(100) NULL,
    DateImport        DATETIME2(0)  NOT NULL DEFAULT GETDATE()
);

IF OBJECT_ID('dbo.stg_tresorerie_payments', 'U') IS NOT NULL DROP TABLE dbo.stg_tresorerie_payments;
CREATE TABLE dbo.stg_tresorerie_payments (
    Id            NVARCHAR(100) NULL,
    SalePaymentId NVARCHAR(50)  NULL,
    SaleRefundId  NVARCHAR(50)  NULL,
    Amount        NVARCHAR(50)  NULL,
    IsPurchase    NVARCHAR(20)  NULL,
    BankAccountId NVARCHAR(100) NULL,
    CaisseId      NVARCHAR(100) NULL,
    CreatedAtUtc  NVARCHAR(50)  NULL,
    CreatedBy     NVARCHAR(50)  NULL,
    Removed       NVARCHAR(20)  NULL,
    ExpenseId     NVARCHAR(50)  NULL,
    DateImport    DATETIME2(0)  NOT NULL DEFAULT GETDATE()
);
GO

PRINT 'ETL logging and staging tables created successfully.';
GO
