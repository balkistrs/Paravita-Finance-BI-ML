-- ============================================================================
-- 01_backup_and_audit_existing.sql
-- Non-destructive backup of existing DW tables in dw_nadine before cleanup
-- ============================================================================
USE dw_nadine;
GO
SET NOCOUNT ON;

IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'backup')
    EXEC('CREATE SCHEMA [backup]');
GO

-- Snapshot existing Dimension & Fact tables only if backup doesn't already exist
IF OBJECT_ID('backup.Dim_Caisse_20261205', 'U') IS NULL
    SELECT * INTO [backup].Dim_Caisse_20261205 FROM dbo.Dim_Caisse;
IF OBJECT_ID('backup.Dim_Client_20261205', 'U') IS NULL
    SELECT * INTO [backup].Dim_Client_20261205 FROM dbo.Dim_Client;
IF OBJECT_ID('backup.Dim_Date_20261205', 'U') IS NULL
    SELECT * INTO [backup].Dim_Date_20261205 FROM dbo.Dim_Date;
IF OBJECT_ID('backup.Dim_ModePaiement_20261205', 'U') IS NULL
    SELECT * INTO [backup].Dim_ModePaiement_20261205 FROM dbo.Dim_ModePaiement;
IF OBJECT_ID('backup.Dim_Produit_20261205', 'U') IS NULL
    SELECT * INTO [backup].Dim_Produit_20261205 FROM dbo.Dim_Produit;
IF OBJECT_ID('backup.Dim_Region_20261205', 'U') IS NULL
    SELECT * INTO [backup].Dim_Region_20261205 FROM dbo.Dim_Region;
IF OBJECT_ID('backup.Dim_TypeDocument_20261205', 'U') IS NULL
    SELECT * INTO [backup].Dim_TypeDocument_20261205 FROM dbo.Dim_TypeDocument;
IF OBJECT_ID('backup.Fact_Ventes_Details_20261205', 'U') IS NULL
    SELECT * INTO [backup].Fact_Ventes_Details_20261205 FROM dbo.Fact_Ventes_Details;
IF OBJECT_ID('backup.Fact_Reglements_Tresorerie_20261205', 'U') IS NULL
    SELECT * INTO [backup].Fact_Reglements_Tresorerie_20261205 FROM dbo.Fact_Reglements_Tresorerie;
GO

PRINT 'Backup schema verified / created successfully.';
GO
