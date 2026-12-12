-- ============================================================================
-- 04_alter_and_prepare_facts.sql
-- Enriches Fact_Ventes_Details & Fact_Reglements_Tresorerie and creates
-- Fact_Paiements for complete sales-to-collections-to-treasury reconciliation.
-- ============================================================================
USE dw_nadine;
GO
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET NOCOUNT ON;

-- 1. Enrich Fact_Ventes_Details
IF COL_LENGTH('dbo.Fact_Ventes_Details', 'TransactionId') IS NULL
    ALTER TABLE dbo.Fact_Ventes_Details ADD TransactionId INT NULL;
IF COL_LENGTH('dbo.Fact_Ventes_Details', 'ModePaiementKey') IS NULL
    ALTER TABLE dbo.Fact_Ventes_Details ADD ModePaiementKey INT NULL;
IF COL_LENGTH('dbo.Fact_Ventes_Details', 'StatutDocument') IS NULL
    ALTER TABLE dbo.Fact_Ventes_Details ADD StatutDocument INT NOT NULL CONSTRAINT DF_FVD_Statut DEFAULT(1);
IF COL_LENGTH('dbo.Fact_Ventes_Details', 'EstBLDejaFacture') IS NULL
    ALTER TABLE dbo.Fact_Ventes_Details ADD EstBLDejaFacture BIT NOT NULL CONSTRAINT DF_FVD_BLFact DEFAULT(0);
IF COL_LENGTH('dbo.Fact_Ventes_Details', 'EstChiffreAffairesValide') IS NULL
    ALTER TABLE dbo.Fact_Ventes_Details ADD EstChiffreAffairesValide BIT NOT NULL CONSTRAINT DF_FVD_CAVal DEFAULT(1);
GO

IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_Fact_Ventes_Details_ModePaiement')
    ALTER TABLE dbo.Fact_Ventes_Details ADD CONSTRAINT FK_Fact_Ventes_Details_ModePaiement
        FOREIGN KEY (ModePaiementKey) REFERENCES dbo.Dim_ModePaiement(ModePaiementKey);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID('dbo.Fact_Ventes_Details') AND name = 'UX_Fact_Ventes_Details_DocItemId')
    CREATE UNIQUE NONCLUSTERED INDEX UX_Fact_Ventes_Details_DocItemId
    ON dbo.Fact_Ventes_Details(DocumentItemId) WHERE DocumentItemId IS NOT NULL;
GO

-- 2. Enrich Fact_Reglements_Tresorerie
IF COL_LENGTH('dbo.Fact_Reglements_Tresorerie', 'TreasuryPaymentId') IS NULL
    ALTER TABLE dbo.Fact_Reglements_Tresorerie ADD TreasuryPaymentId NVARCHAR(100) NULL;
IF COL_LENGTH('dbo.Fact_Reglements_Tresorerie', 'SalePaymentId') IS NULL
    ALTER TABLE dbo.Fact_Reglements_Tresorerie ADD SalePaymentId INT NULL;
IF COL_LENGTH('dbo.Fact_Reglements_Tresorerie', 'ClientKey') IS NULL
    ALTER TABLE dbo.Fact_Reglements_Tresorerie ADD ClientKey INT NULL;
IF COL_LENGTH('dbo.Fact_Reglements_Tresorerie', 'SensFlux') IS NULL
    ALTER TABLE dbo.Fact_Reglements_Tresorerie ADD SensFlux NVARCHAR(20) NULL;
IF COL_LENGTH('dbo.Fact_Reglements_Tresorerie', 'EstAchat') IS NULL
    ALTER TABLE dbo.Fact_Reglements_Tresorerie ADD EstAchat BIT NOT NULL CONSTRAINT DF_FRT_EstAchat DEFAULT(0);
IF COL_LENGTH('dbo.Fact_Reglements_Tresorerie', 'EstOperationCaisse') IS NULL
    ALTER TABLE dbo.Fact_Reglements_Tresorerie ADD EstOperationCaisse BIT NOT NULL CONSTRAINT DF_FRT_EstCaisse DEFAULT(0);
IF COL_LENGTH('dbo.Fact_Reglements_Tresorerie', 'EstSupprime') IS NULL
    ALTER TABLE dbo.Fact_Reglements_Tresorerie ADD EstSupprime BIT NOT NULL CONSTRAINT DF_FRT_EstSupp DEFAULT(0);
IF COL_LENGTH('dbo.Fact_Reglements_Tresorerie', 'DescriptionPaiement') IS NULL
    ALTER TABLE dbo.Fact_Reglements_Tresorerie ADD DescriptionPaiement NVARCHAR(500) NULL;
IF COL_LENGTH('dbo.Fact_Reglements_Tresorerie', 'ReferencePaiement') IS NULL
    ALTER TABLE dbo.Fact_Reglements_Tresorerie ADD ReferencePaiement NVARCHAR(255) NULL;
IF COL_LENGTH('dbo.Fact_Reglements_Tresorerie', 'CreatedByUserId') IS NULL
    ALTER TABLE dbo.Fact_Reglements_Tresorerie ADD CreatedByUserId INT NULL;
GO

IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_Fact_Reglements_Tresorerie_Client')
    ALTER TABLE dbo.Fact_Reglements_Tresorerie ADD CONSTRAINT FK_Fact_Reglements_Tresorerie_Client
        FOREIGN KEY (ClientKey) REFERENCES dbo.Dim_Client(ClientKey);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID('dbo.Fact_Reglements_Tresorerie') AND name = 'UX_Fact_Reglements_TreasuryPaymentId')
    CREATE UNIQUE NONCLUSTERED INDEX UX_Fact_Reglements_TreasuryPaymentId
    ON dbo.Fact_Reglements_Tresorerie(TreasuryPaymentId) WHERE TreasuryPaymentId IS NOT NULL;
GO

-- 3. Create Fact_Paiements (100% of Payment.csv: covers both pre-treasury and treasury-linked payments)
IF OBJECT_ID('dbo.Fact_Paiements', 'U') IS NOT NULL DROP TABLE dbo.Fact_Paiements;
CREATE TABLE dbo.Fact_Paiements (
    PaiementKey       BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    PaymentId         INT                  NOT NULL UNIQUE,
    DateKey           INT                  NOT NULL,
    ClientKey         INT                  NOT NULL,
    ModePaiementKey   INT                  NOT NULL,
    Montant           DECIMAL(18,3)        NOT NULL,
    MontantUtilise    DECIMAL(18,3)        NOT NULL,
    EstAchat          BIT                  NOT NULL DEFAULT(0),
    TypePaiement      NVARCHAR(40)         NOT NULL,
    EstDansTresorerie BIT                  NOT NULL DEFAULT(0),
    EstSupprime       BIT                  NOT NULL DEFAULT(0),
    Description       NVARCHAR(500)        NULL,
    Reference         NVARCHAR(255)        NULL,
    DateInsertion     DATETIME2(0)         NOT NULL DEFAULT GETDATE(),
    CONSTRAINT FK_Fact_Paiements_Date         FOREIGN KEY (DateKey)         REFERENCES dbo.Dim_Date(DateKey),
    CONSTRAINT FK_Fact_Paiements_Client       FOREIGN KEY (ClientKey)       REFERENCES dbo.Dim_Client(ClientKey),
    CONSTRAINT FK_Fact_Paiements_ModePaiement FOREIGN KEY (ModePaiementKey) REFERENCES dbo.Dim_ModePaiement(ModePaiementKey)
);
GO

PRINT 'Fact tables prepared successfully.';
GO
