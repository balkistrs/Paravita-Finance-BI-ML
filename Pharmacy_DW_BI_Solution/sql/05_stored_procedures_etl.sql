-- ============================================================================
-- 05_stored_procedures_etl.sql
-- Helper normalization function, ETL logging helper, and post-load enrichment
-- ============================================================================
USE dw_nadine;
GO
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
GO

-- 1. Text normalization function for matching document_items to Dim_Produit
CREATE OR ALTER FUNCTION dbo.fn_NormaliserTexteProduit (@t NVARCHAR(MAX))
RETURNS NVARCHAR(500)
AS
BEGIN
    IF @t IS NULL RETURN N'';
    DECLARE @clean NVARCHAR(MAX) = dbo.fn_EnleverHtml(@t);
    -- Uppercase and fold common accented characters + question-mark encoding artifacts
    SET @clean = UPPER(LTRIM(RTRIM(@clean)));
    SET @clean = TRANSLATE(
        @clean,
        N'ÀÁÂÃÄÅÉÈÊËÌÍÎÏÒÓÔÕÖÙÚÛÜÇÑÝŸ',
        N'AAAAAAEEEEIIIIOOOOOUUUUCNYY'
    );
    -- Normalize common punctuation to spaces
    SET @clean = REPLACE(@clean, N'?', N' ');
    SET @clean = REPLACE(@clean, N'/', N' ');
    SET @clean = REPLACE(@clean, N'-', N' ');
    SET @clean = REPLACE(@clean, N'+', N' ');
    SET @clean = REPLACE(@clean, N'.', N' ');
    SET @clean = REPLACE(@clean, N',', N' ');
    SET @clean = REPLACE(@clean, N'''', N' ');
    -- Collapse repeated spaces
    WHILE CHARINDEX(N'  ', @clean) > 0
        SET @clean = REPLACE(@clean, N'  ', N' ');
    RETURN LEFT(LTRIM(RTRIM(@clean)), 500);
END;
GO

-- 2. ETL Logging Stored Procedure
CREATE OR ALTER PROCEDURE dbo.sp_Log_ETL_Step
    @BatchId      UNIQUEIDENTIFIER,
    @PackageName  NVARCHAR(150),
    @TaskName     NVARCHAR(200),
    @TargetTable  NVARCHAR(150) = NULL,
    @Status       NVARCHAR(30),
    @RowsRead     INT = NULL,
    @RowsInserted INT = NULL,
    @RowsUpdated  INT = NULL,
    @RowsRejected INT = NULL,
    @Notes        NVARCHAR(1000) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    INSERT INTO dbo.ETL_Execution_Log (
        BatchId, PackageName, TaskName, TargetTable, StartTime, EndTime,
        Status, RowsRead, RowsInserted, RowsUpdated, RowsRejected, Notes
    )
    VALUES (
        ISNULL(@BatchId, NEWID()), @PackageName, @TaskName, @TargetTable, GETDATE(), GETDATE(),
        @Status, @RowsRead, @RowsInserted, @RowsUpdated, @RowsRejected, @Notes
    );
END;
GO

-- 3. Post-Load Dimension Enrichment & SCD Type 1 Sync (called by 2_Dimensions_Load.dtsx)
CREATE OR ALTER PROCEDURE dbo.sp_Enrich_Dimensions_After_SSIS
    @BatchId UNIQUEIDENTIFIER = NULL
AS
BEGIN
    SET NOCOUNT ON;

    -- A. Update existing Dim_Client attributes (SCD Type 1) and resolve RegionKey
    ;WITH src AS (
        SELECT
            LTRIM(RTRIM(c.Code)) AS CodeClient,
            TRY_CAST(REPLACE(LTRIM(RTRIM(c.Code)), N'CL', N'') AS INT) AS CompanyId,
            LTRIM(RTRIM(
                CASE WHEN CHARINDEX(N'—', c.Nom) > 0
                     THEN SUBSTRING(c.Nom, CHARINDEX(N'—', c.Nom) + 1, LEN(c.Nom))
                     WHEN CHARINDEX(N'-', c.Nom) > 0 AND LEFT(LTRIM(c.Nom), 1) BETWEEN '0' AND '9'
                     THEN SUBSTRING(c.Nom, CHARINDEX(N'-', c.Nom) + 1, LEN(c.Nom))
                     ELSE c.Nom
                END
            )) AS NomClient,
            LTRIM(RTRIM(c.Adresse)) AS Adresse,
            LTRIM(RTRIM(c.Code_postal)) AS CodePostal,
            LTRIM(RTRIM(c.Ville)) AS Ville,
            LTRIM(RTRIM(c.Pays)) AS Pays,
            LTRIM(RTRIM(c.E_Mail)) AS Email,
            ISNULL(TRY_CAST(REPLACE(c.Solde_initial, ',', '.') AS DECIMAL(18,3)), 0) AS SoldeInitial,
            ISNULL(TRY_CAST(REPLACE(c.Solde, ',', '.') AS DECIMAL(18,3)), 0) AS SoldeActuel,
            ISNULL(r.RegionKey, -1) AS RegionKey,
            CASE
                WHEN c.Nom LIKE N'%Client particulier%' THEN N'Particulier'
                WHEN c.Nom LIKE N'%Pharmacie%' OR c.Nom LIKE N'%Clinique%' OR c.Nom LIKE N'%Soci%' THEN N'Professionnel'
                ELSE N'Client Référencé'
            END AS SegmentClient
        FROM dbo.stg_clients c
        LEFT JOIN dbo.Dim_Region r ON UPPER(LTRIM(RTRIM(r.Ville))) = UPPER(LTRIM(RTRIM(c.Ville))) AND r.RegionKey > 0
        WHERE NULLIF(LTRIM(RTRIM(c.Code)), N'') IS NOT NULL
    )
    UPDATE dc
    SET dc.NomClient          = s.NomClient,
        dc.Adresse            = s.Adresse,
        dc.CodePostal         = s.CodePostal,
        dc.Ville              = s.Ville,
        dc.Pays               = s.Pays,
        dc.Email              = s.Email,
        dc.SoldeInitial       = s.SoldeInitial,
        dc.SoldeActuel        = s.SoldeActuel,
        dc.CompanyId          = s.CompanyId,
        dc.RegionKey          = s.RegionKey,
        dc.EstClientIdentifie = 1,
        dc.SegmentClient      = s.SegmentClient
    FROM dbo.Dim_Client dc
    INNER JOIN src s ON dc.CodeClient = s.CodeClient;

    -- Mark N/A client cleanly
    UPDATE dbo.Dim_Client
    SET CompanyId = -1, EstClientIdentifie = 0, SegmentClient = N'Non identifié', RegionKey = -1
    WHERE CodeClient = N'N/A';

    -- B. Add Walk-In POS Client (Company_Id = 2) and unexported Sell Company_Ids
    --    so that 100% of sales transactions map to a valid, distinct client entity
    IF NOT EXISTS (SELECT 1 FROM dbo.Dim_Client WHERE CompanyId = 2)
    BEGIN
        INSERT INTO dbo.Dim_Client (
            CodeClient, NomClient, Adresse, CodePostal, Ville, Pays, Email,
            SoldeInitial, SoldeActuel, CompanyId, RegionKey, EstClientIdentifie, SegmentClient, DateInsertion
        )
        VALUES (
            N'CL0002', N'Client Comptoir (Passager POS)', N'Comptoir Officine', N'--', N'Inconnu', N'Inconnu', N'N/A',
            0, 0, 2, -1, 0, N'Client Comptoir (POS)', GETDATE()
        );
    END;

    ;WITH missing_sell_clients AS (
        SELECT DISTINCT TRY_CAST(t.Company_Id AS INT) AS CompanyId
        FROM dbo.stg_transactions t
        INNER JOIN dbo.stg_documents d ON d.Transaction_Id = t.Id
        INNER JOIN dbo.stg_document_types dt ON dt.Id = d.DocumentType_Id
        WHERE UPPER(LTRIM(RTRIM(dt.IsSellType))) IN (N'VRAI', N'1', N'TRUE')
          AND TRY_CAST(t.Company_Id AS INT) IS NOT NULL
          AND TRY_CAST(t.Company_Id AS INT) > 0
          AND NOT EXISTS (SELECT 1 FROM dbo.Dim_Client dc WHERE dc.CompanyId = TRY_CAST(t.Company_Id AS INT))
    )
    INSERT INTO dbo.Dim_Client (
        CodeClient, NomClient, Adresse, CodePostal, Ville, Pays, Email,
        SoldeInitial, SoldeActuel, CompanyId, RegionKey, EstClientIdentifie, SegmentClient, DateInsertion
    )
    SELECT
        CONCAT(N'CL', RIGHT(CONCAT(N'0000', m.CompanyId), 4)),
        CONCAT(N'Client Non Référencé #', m.CompanyId),
        N'Non renseignée', N'--', N'Inconnu', N'Inconnu', N'N/A',
        0, 0, m.CompanyId, -1, 0, N'Non référencé (Export)', GETDATE()
    FROM missing_sell_clients m
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.Dim_Client dc
        WHERE dc.CodeClient = CONCAT(N'CL', RIGHT(CONCAT(N'0000', m.CompanyId), 4))
    );

    -- C. Enrich Dim_Produit: normalized matching text, catalog stock, and inferred non-catalog sold products
    UPDATE dp
    SET dp.DesignationNormalisee = dbo.fn_NormaliserTexteProduit(dp.Designation),
        dp.EstCatalogue = CASE WHEN dp.CodeProduit = N'N/A' OR dp.CodeProduit LIKE N'UNCAT_%' THEN 0 ELSE 1 END
    FROM dbo.Dim_Produit dp;

    -- Sync catalog prices & stock from stg_produits (SCD Type 1)
    ;WITH prod_src AS (
        SELECT
            LTRIM(RTRIM(Code)) AS CodeProduit,
            COALESCE(NULLIF(LTRIM(RTRIM(D_signation)), N''), NULLIF(LTRIM(RTRIM(Libell)), N''), N'Produit sans nom') AS Designation,
            ISNULL(NULLIF(LTRIM(RTRIM(Famille)), N''), N'Non classé') AS Famille,
            ISNULL(NULLIF(LTRIM(RTRIM(Marque)), N''), N'Sans marque') AS Marque,
            TRY_CAST(REPLACE(Prix_d_achat_HT, ',', '.') AS DECIMAL(18,3)) AS PrixAchatHT,
            TRY_CAST(REPLACE(Prix_de_vente_HT, ',', '.') AS DECIMAL(18,3)) AS PrixVenteHT,
            TRY_CAST(REPLACE(Tva, ',', '.') AS DECIMAL(18,2)) AS TauxTVA,
            TRY_CAST(REPLACE(Prix_de_vente_TTC, ',', '.') AS DECIMAL(18,3)) AS PrixVenteTTC,
            ISNULL(NULLIF(LTRIM(RTRIM(Unit)), N''), N'Unité') AS Unite,
            TRY_CAST(REPLACE(Quantit, ',', '.') AS DECIMAL(18,3)) AS QuantiteStock,
            TRY_CAST(REPLACE(Quantit__d_Alerte, ',', '.') AS DECIMAL(18,3)) AS QuantiteAlerte,
            ROW_NUMBER() OVER (PARTITION BY LTRIM(RTRIM(Code)) ORDER BY LTRIM(RTRIM(Code))) AS rn
        FROM dbo.stg_produits
        WHERE NULLIF(LTRIM(RTRIM(Code)), N'') IS NOT NULL
    )
    UPDATE dp
    SET dp.Designation           = s.Designation,
        dp.DesignationNormalisee = dbo.fn_NormaliserTexteProduit(s.Designation),
        dp.Famille               = s.Famille,
        dp.Marque                = s.Marque,
        dp.PrixAchatHT           = s.PrixAchatHT,
        dp.PrixVenteHT           = s.PrixVenteHT,
        dp.TauxTVA               = s.TauxTVA,
        dp.PrixVenteTTC          = s.PrixVenteTTC,
        dp.Unite                 = s.Unite,
        dp.QuantiteStock         = s.QuantiteStock,
        dp.QuantiteAlerte        = s.QuantiteAlerte,
        dp.EstCatalogue          = 1
    FROM dbo.Dim_Produit dp
    INNER JOIN prod_src s ON dp.CodeProduit = s.CodeProduit AND s.rn = 1;

    -- Insert inferred products for sold document_items whose normalized description is absent from Dim_Produit
    -- NOTE: PrixAchatHT remains NULL (never invented!) so Margin calculations stay strictly accurate.
    ;WITH sold_items AS (
        SELECT DISTINCT
            dbo.fn_NormaliserTexteProduit(di.Description) AS NormDesc,
            LEFT(LTRIM(RTRIM(dbo.fn_EnleverHtml(di.Description))), 500) AS CleanDesc,
            TRY_CAST(REPLACE(di.Tva, ',', '.') AS DECIMAL(18,2)) AS TauxTVA
        FROM dbo.stg_document_items di
        WHERE NULLIF(LTRIM(RTRIM(di.ProductStock_Id)), N'') IS NOT NULL
          AND dbo.fn_NormaliserTexteProduit(di.Description) <> N''
    ),
    dedup_unmatched AS (
        SELECT
            s.NormDesc,
            MIN(s.CleanDesc) AS CleanDesc,
            MAX(s.TauxTVA) AS TauxTVA,
            CONCAT(N'UNCAT_', ABS(CHECKSUM(s.NormDesc))) AS CodeProduit
        FROM sold_items s
        WHERE NOT EXISTS (
            SELECT 1 FROM dbo.Dim_Produit dp WHERE dp.DesignationNormalisee = s.NormDesc
        )
        GROUP BY s.NormDesc
    )
    INSERT INTO dbo.Dim_Produit (
        CodeProduit, Designation, DesignationNormalisee, Famille, Marque,
        PrixAchatHT, PrixVenteHT, TauxTVA, PrixVenteTTC, Unite, EstCatalogue, DateInsertion
    )
    SELECT
        u.CodeProduit,
        u.CleanDesc,
        u.NormDesc,
        N'Hors Catalogue',
        N'Non référencée',
        NULL, NULL, u.TauxTVA, NULL, N'Unité', 0, GETDATE()
    FROM dedup_unmatched u
    WHERE NOT EXISTS (SELECT 1 FROM dbo.Dim_Produit dp WHERE dp.CodeProduit = u.CodeProduit);

    -- D. Update Dim_TypeDocument Categories & Flags
    UPDATE dbo.Dim_TypeDocument
    SET CategorieDocument = CASE
        WHEN TypeDocId = 6 THEN N'Vente Comptoir'
        WHEN TypeDocId = 1 THEN N'Facture Client'
        WHEN TypeDocId = 5 THEN N'Bon de Livraison'
        WHEN TypeDocId IN (4, 7) THEN N'Avoir / Retour Client'
        WHEN TypeDocId IN (2, 3, 8) THEN N'Devis / Commande'
        WHEN TypeDocId IN (20, 21, 22, 23, 24) THEN N'Achat Fournisseur'
        WHEN TypeDocId IN (40, 41) THEN N'Mouvement Stock'
        ELSE N'Autre'
    END;

    -- E. Ensure Dim_Caisse HasClients/Clean names
    UPDATE dbo.Dim_Caisse
    SET CaisseId = UPPER(LTRIM(RTRIM(CaisseId)));

    -- F. Ensure Dim_ModePaiement has clean French labels
    UPDATE dbo.Dim_ModePaiement
    SET NomMode = CASE ModePaiementId
        WHEN 0  THEN N'Non spécifié'
        WHEN 1  THEN N'Chèque'
        WHEN 4  THEN N'Virement / Autre'
        WHEN 5  THEN N'Carte Bancaire'
        WHEN 7  THEN N'Crédit Client'
        WHEN 11 THEN N'Espèces'
        WHEN 21 THEN N'Jetons / Bon'
        ELSE NomMode
    END;

    EXEC dbo.sp_Log_ETL_Step
        @BatchId = @BatchId,
        @PackageName = N'2_Dimensions_Load',
        @TaskName = N'sp_Enrich_Dimensions_After_SSIS',
        @TargetTable = N'All Dimensions',
        @Status = N'SUCCESS',
        @Notes = N'Dimensions enriched and synchronized cleanly.';
END;
GO

PRINT 'ETL procedures and normalization function created successfully.';
GO
