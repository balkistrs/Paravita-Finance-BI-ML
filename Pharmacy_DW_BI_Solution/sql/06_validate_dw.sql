-- ============================================================================
-- 06_validate_dw.sql
-- Comprehensive Phase 3 Data Warehouse Validation & Financial Reconciliation
-- ============================================================================
USE dw_nadine;
GO
SET NOCOUNT ON;

PRINT '=== 1. TABLE ROW COUNTS ===';
SELECT s.name AS SchemaName, t.name AS TableName, SUM(p.rows) AS RowCountActual
FROM sys.tables t
INNER JOIN sys.schemas s ON t.schema_id = s.schema_id
INNER JOIN sys.partitions p ON t.object_id = p.object_id AND p.index_id IN (0,1)
WHERE s.name = 'dbo' AND (t.name LIKE 'Dim_%' OR t.name LIKE 'Fact_%' OR t.name LIKE 'stg_%' OR t.name LIKE 'ETL_%')
GROUP BY s.name, t.name
ORDER BY CASE WHEN t.name LIKE 'Dim_%' THEN 1 WHEN t.name LIKE 'Fact_%' THEN 2 WHEN t.name LIKE 'stg_%' THEN 3 ELSE 4 END, t.name;

PRINT '=== 2. DIMENSION UNIQUENESS CHECK (MUST BE 0 DUPLICATES) ===';
SELECT 'Dim_Client' AS DimTable, COUNT(*) - COUNT(DISTINCT CodeClient) AS Duplicates FROM dbo.Dim_Client
UNION ALL SELECT 'Dim_Produit', COUNT(*) - COUNT(DISTINCT CodeProduit) FROM dbo.Dim_Produit
UNION ALL SELECT 'Dim_TypeDocument', COUNT(*) - COUNT(DISTINCT TypeDocId) FROM dbo.Dim_TypeDocument
UNION ALL SELECT 'Dim_ModePaiement', COUNT(*) - COUNT(DISTINCT ModePaiementId) FROM dbo.Dim_ModePaiement
UNION ALL SELECT 'Dim_Caisse', COUNT(*) - COUNT(DISTINCT CaisseId) FROM dbo.Dim_Caisse
UNION ALL SELECT 'Dim_Region', COUNT(*) - COUNT(DISTINCT RegionKey) FROM dbo.Dim_Region
UNION ALL SELECT 'Dim_Date', COUNT(*) - COUNT(DISTINCT DateKey) FROM dbo.Dim_Date;

PRINT '=== 3. REFERENTIAL INTEGRITY / ORPHAN CHECK (MUST BE 0 ORPHANS) ===';
SELECT 'Fact_Ventes_Details -> Dim_Date' AS CheckName, COUNT(*) AS OrphanRows
FROM dbo.Fact_Ventes_Details f LEFT JOIN dbo.Dim_Date d ON f.DateKey = d.DateKey WHERE d.DateKey IS NULL
UNION ALL
SELECT 'Fact_Ventes_Details -> Dim_Client', COUNT(*)
FROM dbo.Fact_Ventes_Details f LEFT JOIN dbo.Dim_Client c ON f.ClientKey = c.ClientKey WHERE c.ClientKey IS NULL
UNION ALL
SELECT 'Fact_Ventes_Details -> Dim_Produit', COUNT(*)
FROM dbo.Fact_Ventes_Details f LEFT JOIN dbo.Dim_Produit p ON f.ProduitKey = p.ProduitKey WHERE p.ProduitKey IS NULL
UNION ALL
SELECT 'Fact_Ventes_Details -> Dim_TypeDocument', COUNT(*)
FROM dbo.Fact_Ventes_Details f LEFT JOIN dbo.Dim_TypeDocument t ON f.TypeDocKey = t.TypeDocKey WHERE t.TypeDocKey IS NULL
UNION ALL
SELECT 'Fact_Ventes_Details -> Dim_ModePaiement', COUNT(*)
FROM dbo.Fact_Ventes_Details f LEFT JOIN dbo.Dim_ModePaiement m ON f.ModePaiementKey = m.ModePaiementKey WHERE m.ModePaiementKey IS NULL
UNION ALL
SELECT 'Dim_Client -> Dim_Region', COUNT(*)
FROM dbo.Dim_Client c LEFT JOIN dbo.Dim_Region r ON c.RegionKey = r.RegionKey WHERE r.RegionKey IS NULL
UNION ALL
SELECT 'Fact_Reglements_Tresorerie -> Dim_Date', COUNT(*)
FROM dbo.Fact_Reglements_Tresorerie f LEFT JOIN dbo.Dim_Date d ON f.DateKey = d.DateKey WHERE d.DateKey IS NULL
UNION ALL
SELECT 'Fact_Reglements_Tresorerie -> Dim_Caisse', COUNT(*)
FROM dbo.Fact_Reglements_Tresorerie f LEFT JOIN dbo.Dim_Caisse c ON f.CaisseKey = c.CaisseKey WHERE c.CaisseKey IS NULL
UNION ALL
SELECT 'Fact_Reglements_Tresorerie -> Dim_ModePaiement', COUNT(*)
FROM dbo.Fact_Reglements_Tresorerie f LEFT JOIN dbo.Dim_ModePaiement m ON f.ModePaiementKey = m.ModePaiementKey WHERE m.ModePaiementKey IS NULL
UNION ALL
SELECT 'Fact_Reglements_Tresorerie -> Dim_Client', COUNT(*)
FROM dbo.Fact_Reglements_Tresorerie f LEFT JOIN dbo.Dim_Client c ON f.ClientKey = c.ClientKey WHERE c.ClientKey IS NULL
UNION ALL
SELECT 'Fact_Paiements -> Dim_Date', COUNT(*)
FROM dbo.Fact_Paiements f LEFT JOIN dbo.Dim_Date d ON f.DateKey = d.DateKey WHERE d.DateKey IS NULL
UNION ALL
SELECT 'Fact_Paiements -> Dim_Client', COUNT(*)
FROM dbo.Fact_Paiements f LEFT JOIN dbo.Dim_Client c ON f.ClientKey = c.ClientKey WHERE c.ClientKey IS NULL
UNION ALL
SELECT 'Fact_Paiements -> Dim_ModePaiement', COUNT(*)
FROM dbo.Fact_Paiements f LEFT JOIN dbo.Dim_ModePaiement m ON f.ModePaiementKey = m.ModePaiementKey WHERE m.ModePaiementKey IS NULL;

PRINT '=== 4. DUPLICATE FACT GRAIN CHECK ===';
SELECT COUNT(*) - COUNT(DISTINCT DocumentItemId) AS DuplicateSalesLines FROM dbo.Fact_Ventes_Details;
SELECT COUNT(*) - COUNT(DISTINCT TreasuryPaymentId) AS DuplicateTreasuryMovements FROM dbo.Fact_Reglements_Tresorerie;
SELECT COUNT(*) - COUNT(DISTINCT PaymentId) AS DuplicatePayments FROM dbo.Fact_Paiements;

PRINT '=== 5. FINANCIAL RECONCILIATION SUMMARY ===';
SELECT
    td.TypeDocId,
    td.NomType,
    f.EstBLDejaFacture,
    f.EstChiffreAffairesValide,
    COUNT(DISTINCT f.DocumentId) AS NbDocuments,
    COUNT(*) AS NbLines,
    SUM(f.MontantNetHT) AS TotalNetHT,
    SUM(f.MontantTTC) AS TotalTTC,
    SUM(f.MargeBrute) AS TotalMargeBruteCatalog
FROM dbo.Fact_Ventes_Details f
INNER JOIN dbo.Dim_TypeDocument td ON f.TypeDocKey = td.TypeDocKey
GROUP BY td.TypeDocId, td.NomType, f.EstBLDejaFacture, f.EstChiffreAffairesValide
ORDER BY td.TypeDocId, f.EstBLDejaFacture;

SELECT
    SensFlux,
    EstAchat,
    EstOperationCaisse,
    EstSupprime,
    COUNT(*) AS NbMovements,
    SUM(Montant) AS TotalMontant
FROM dbo.Fact_Reglements_Tresorerie
GROUP BY SensFlux, EstAchat, EstOperationCaisse, EstSupprime
ORDER BY EstSupprime, EstAchat, EstOperationCaisse;

SELECT
    TypePaiement,
    EstAchat,
    EstDansTresorerie,
    EstSupprime,
    COUNT(*) AS NbPayments,
    SUM(Montant) AS TotalMontant
FROM dbo.Fact_Paiements
GROUP BY TypePaiement, EstAchat, EstDansTresorerie, EstSupprime
ORDER BY EstSupprime, EstAchat, EstDansTresorerie;
GO
