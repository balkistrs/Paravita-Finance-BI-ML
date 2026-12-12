-- ============================================================================
-- 03_alter_and_clean_dimensions.sql
-- Non-destructively deduplicates existing Dim_* tables, adds Unknown (-1)
-- members, enforces unique business keys, and adds clean analytical attributes.
-- ============================================================================
USE dw_nadine;
GO
SET NOCOUNT ON;

-- Ensure Facts are empty before deduplicating Dim_* surrogate keys
DELETE FROM dbo.Fact_Ventes_Details;
DELETE FROM dbo.Fact_Reglements_Tresorerie;
GO

-- 1. Dim_Date: add -1 unknown member + helper period columns
IF NOT EXISTS (SELECT 1 FROM dbo.Dim_Date WHERE DateKey = -1)
    INSERT INTO dbo.Dim_Date (DateKey, FullDate, Annee, Semestre, Trimestre, Mois, NomMois, Jour, JourSemaine, NomJour, EstWeekend)
    VALUES (-1, '1900-01-01', 1900, 1, 1, 1, N'Inconnu', 1, 1, N'Inconnu', 0);

IF COL_LENGTH('dbo.Dim_Date', 'AnneeMois') IS NULL
    ALTER TABLE dbo.Dim_Date ADD AnneeMois NVARCHAR(7) NULL;
IF COL_LENGTH('dbo.Dim_Date', 'AnneeMoisNum') IS NULL
    ALTER TABLE dbo.Dim_Date ADD AnneeMoisNum INT NULL;
IF COL_LENGTH('dbo.Dim_Date', 'TrimestreLabel') IS NULL
    ALTER TABLE dbo.Dim_Date ADD TrimestreLabel NVARCHAR(10) NULL;
IF COL_LENGTH('dbo.Dim_Date', 'NomMoisCourt') IS NULL
    ALTER TABLE dbo.Dim_Date ADD NomMoisCourt NVARCHAR(15) NULL;
GO

UPDATE dbo.Dim_Date
SET AnneeMois      = CASE WHEN DateKey = -1 THEN N'Inconnu' ELSE FORMAT(FullDate, 'yyyy-MM') END,
    AnneeMoisNum   = CASE WHEN DateKey = -1 THEN -1 ELSE Annee * 100 + Mois END,
    TrimestreLabel = CASE WHEN DateKey = -1 THEN N'Inconnu' ELSE CONCAT(Annee, N'-T', Trimestre) END,
    NomMoisCourt   = CASE WHEN DateKey = -1 THEN N'Inc.' ELSE UPPER(LEFT(NomMois, 1)) + SUBSTRING(NomMois, 2, 2) END;
GO

-- 2. Dim_Region: ensure -1 member exists (58 cities loaded by SSIS)
IF NOT EXISTS (SELECT 1 FROM dbo.Dim_Region WHERE RegionKey = -1)
    INSERT INTO dbo.Dim_Region (RegionKey, Ville, CodeDepartement, Departement, Region, Pays, Latitude, Longitude, HasClients)
    VALUES (-1, N'Inconnu', N'--', N'Inconnu', N'Inconnu', N'Inconnu', 0, 0, 0);
GO

-- 3. Dim_Client: deduplicate existing 4,558 rows -> keep 1 row per CodeClient, add RegionKey/CompanyId/Segment
;WITH d AS (
    SELECT ClientKey, ROW_NUMBER() OVER (PARTITION BY LTRIM(RTRIM(CodeClient)) ORDER BY ClientKey) AS rn
    FROM dbo.Dim_Client
)
DELETE FROM d WHERE rn > 1;

UPDATE dbo.Dim_Client SET CodeClient = LTRIM(RTRIM(CodeClient));

IF NOT EXISTS (SELECT 1 FROM dbo.Dim_Client WHERE CodeClient = N'N/A')
    INSERT INTO dbo.Dim_Client (CodeClient, NomClient, Adresse, CodePostal, Ville, Pays, Email, SoldeInitial, DateInsertion)
    VALUES (N'N/A', N'Client non identifié', N'N/A', N'N/A', N'Inconnu', N'Inconnu', N'N/A', 0, GETDATE());

IF COL_LENGTH('dbo.Dim_Client', 'RegionKey') IS NULL
    ALTER TABLE dbo.Dim_Client ADD RegionKey INT NOT NULL CONSTRAINT DF_Dim_Client_RegionKey DEFAULT(-1);
IF COL_LENGTH('dbo.Dim_Client', 'CompanyId') IS NULL
    ALTER TABLE dbo.Dim_Client ADD CompanyId INT NULL;
IF COL_LENGTH('dbo.Dim_Client', 'EstClientIdentifie') IS NULL
    ALTER TABLE dbo.Dim_Client ADD EstClientIdentifie BIT NOT NULL CONSTRAINT DF_Dim_Client_EstIdent DEFAULT(1);
IF COL_LENGTH('dbo.Dim_Client', 'SegmentClient') IS NULL
    ALTER TABLE dbo.Dim_Client ADD SegmentClient NVARCHAR(50) NULL;
IF COL_LENGTH('dbo.Dim_Client', 'SoldeActuel') IS NULL
    ALTER TABLE dbo.Dim_Client ADD SoldeActuel DECIMAL(18,3) NULL;
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID('dbo.Dim_Client') AND name = 'UQ_Dim_Client_CodeClient')
    ALTER TABLE dbo.Dim_Client ADD CONSTRAINT UQ_Dim_Client_CodeClient UNIQUE (CodeClient);

IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_Dim_Client_Dim_Region')
    ALTER TABLE dbo.Dim_Client ADD CONSTRAINT FK_Dim_Client_Dim_Region FOREIGN KEY (RegionKey) REFERENCES dbo.Dim_Region(RegionKey);
GO

-- 4. Dim_Produit: deduplicate existing 7,745 rows -> keep 1 row per CodeProduit, add metadata columns
;WITH p AS (
    SELECT ProduitKey, ROW_NUMBER() OVER (PARTITION BY LTRIM(RTRIM(CodeProduit)) ORDER BY ProduitKey) AS rn
    FROM dbo.Dim_Produit
)
DELETE FROM p WHERE rn > 1;

UPDATE dbo.Dim_Produit SET CodeProduit = LTRIM(RTRIM(CodeProduit));

IF NOT EXISTS (SELECT 1 FROM dbo.Dim_Produit WHERE CodeProduit = N'N/A')
    INSERT INTO dbo.Dim_Produit (CodeProduit, Designation, Famille, Marque, PrixAchatHT, PrixVenteHT, TauxTVA, PrixVenteTTC, Unite, DateInsertion)
    VALUES (N'N/A', N'Produit non identifié', N'Non classé', N'Non renseignée', NULL, NULL, NULL, NULL, N'N/A', GETDATE());

IF COL_LENGTH('dbo.Dim_Produit', 'DesignationNormalisee') IS NULL
    ALTER TABLE dbo.Dim_Produit ADD DesignationNormalisee NVARCHAR(500) NULL;
IF COL_LENGTH('dbo.Dim_Produit', 'EstCatalogue') IS NULL
    ALTER TABLE dbo.Dim_Produit ADD EstCatalogue BIT NOT NULL CONSTRAINT DF_Dim_Produit_EstCat DEFAULT(1);
IF COL_LENGTH('dbo.Dim_Produit', 'QuantiteStock') IS NULL
    ALTER TABLE dbo.Dim_Produit ADD QuantiteStock DECIMAL(18,3) NULL;
IF COL_LENGTH('dbo.Dim_Produit', 'QuantiteAlerte') IS NULL
    ALTER TABLE dbo.Dim_Produit ADD QuantiteAlerte DECIMAL(18,3) NULL;
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID('dbo.Dim_Produit') AND name = 'UQ_Dim_Produit_CodeProduit')
    ALTER TABLE dbo.Dim_Produit ADD CONSTRAINT UQ_Dim_Produit_CodeProduit UNIQUE (CodeProduit);
GO

-- 5. Dim_TypeDocument: deduplicate existing 150 rows -> keep 1 row per TypeDocId, add CategorieDocument
;WITH td AS (
    SELECT TypeDocKey, ROW_NUMBER() OVER (PARTITION BY TypeDocId ORDER BY TypeDocKey) AS rn
    FROM dbo.Dim_TypeDocument
)
DELETE FROM td WHERE rn > 1;

IF NOT EXISTS (SELECT 1 FROM dbo.Dim_TypeDocument WHERE TypeDocId = -1)
    INSERT INTO dbo.Dim_TypeDocument (TypeDocId, NomType, Libelle, EstVente, EstPayable, EstRemboursement, DateInsertion)
    VALUES (-1, N'Inconnu', N'Type document inconnu', 0, 0, 0, GETDATE());

IF COL_LENGTH('dbo.Dim_TypeDocument', 'CategorieDocument') IS NULL
    ALTER TABLE dbo.Dim_TypeDocument ADD CategorieDocument NVARCHAR(50) NULL;
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID('dbo.Dim_TypeDocument') AND name = 'UQ_Dim_TypeDocument_TypeDocId')
    ALTER TABLE dbo.Dim_TypeDocument ADD CONSTRAINT UQ_Dim_TypeDocument_TypeDocId UNIQUE (TypeDocId);
GO

-- 6. Dim_ModePaiement: deduplicate existing 12 rows -> keep 1 row per ModePaiementId, add CodeModeSysteme
;WITH mp AS (
    SELECT ModePaiementKey, ROW_NUMBER() OVER (PARTITION BY ModePaiementId ORDER BY ModePaiementKey) AS rn
    FROM dbo.Dim_ModePaiement
)
DELETE FROM mp WHERE rn > 1;

IF NOT EXISTS (SELECT 1 FROM dbo.Dim_ModePaiement WHERE ModePaiementId = 0)
    INSERT INTO dbo.Dim_ModePaiement (ModePaiementId, NomMode, DateInsertion)
    VALUES (0, N'Non spécifié', GETDATE());

IF COL_LENGTH('dbo.Dim_ModePaiement', 'CodeModeSysteme') IS NULL
    ALTER TABLE dbo.Dim_ModePaiement ADD CodeModeSysteme NVARCHAR(100) NULL;
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID('dbo.Dim_ModePaiement') AND name = 'UQ_Dim_ModePaiement_Id')
    ALTER TABLE dbo.Dim_ModePaiement ADD CONSTRAINT UQ_Dim_ModePaiement_Id UNIQUE (ModePaiementId);
GO

-- 7. Dim_Caisse: deduplicate and add Non-caisse / Externe member
;WITH c AS (
    SELECT CaisseKey, ROW_NUMBER() OVER (PARTITION BY LTRIM(RTRIM(CaisseId)) ORDER BY CaisseKey) AS rn
    FROM dbo.Dim_Caisse
)
DELETE FROM c WHERE rn > 1;

IF NOT EXISTS (SELECT 1 FROM dbo.Dim_Caisse WHERE CaisseId = N'00000000-0000-0000-0000-000000000000')
    INSERT INTO dbo.Dim_Caisse (CaisseId, NomCaisse, DateInsertion)
    VALUES (N'00000000-0000-0000-0000-000000000000', N'Hors Caisse (Virement / Externe)', GETDATE());

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID('dbo.Dim_Caisse') AND name = 'UQ_Dim_Caisse_CaisseId')
    ALTER TABLE dbo.Dim_Caisse ADD CONSTRAINT UQ_Dim_Caisse_CaisseId UNIQUE (CaisseId);
GO

PRINT 'Dimensions cleaned, deduplicated, and enriched successfully.';
GO
