# ============================================================================
# run_etl_pipeline.ps1
# Executes the exact Staging -> Dimensions -> Facts logic defined in the SSIS
# solution (for environments where standalone DTExec Standard Edition is not
# licensed outside SSDT). Uses .NET TextFieldParser + SqlBulkCopy + SQL Server.
# ============================================================================
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName Microsoft.VisualBasic

$connStr = "Server=BALKIS\MSSQLSERVER01;Database=dw_nadine;Integrated Security=True;TrustServerCertificate=True;"
$conn = New-Object System.Data.SqlClient.SqlConnection($connStr)
$conn.Open()

$batchId = [Guid]::NewGuid().ToString()
Write-Output "=== Starting Pharmacy DW ETL Batch: $batchId ==="

function Exec-Sql($sql) {
    $cmd = $conn.CreateCommand()
    $cmd.CommandText = $sql
    $cmd.CommandTimeout = 300
    [void]$cmd.ExecuteNonQuery()
}

function Load-CsvToStaging($csvPath, $tableName, $colMap, $intCols, $decCols=@(), $boolCols=@()) {
    Write-Output "Loading $tableName from $(Split-Path $csvPath -Leaf)..."
    Exec-Sql "TRUNCATE TABLE dbo.$tableName;"

    $dt = New-Object System.Data.DataTable
    foreach ($col in $colMap.Values) {
        if ($intCols -contains $col) {
            [void]$dt.Columns.Add($col, [int])
        } elseif ($decCols -contains $col) {
            [void]$dt.Columns.Add($col, [decimal])
        } elseif ($boolCols -contains $col) {
            [void]$dt.Columns.Add($col, [bool])
        } else {
            [void]$dt.Columns.Add($col, [string])
        }
    }

    $parser = New-Object Microsoft.VisualBasic.FileIO.TextFieldParser($csvPath, [System.Text.Encoding]::UTF8)
    $parser.TextFieldType = [Microsoft.VisualBasic.FileIO.FieldType]::Delimited
    $parser.SetDelimiters(",")
    $parser.HasFieldsEnclosedInQuotes = $true
    $parser.TrimWhiteSpace = $false

    $headers = $parser.ReadFields()
    $rowCount = 0
    while (-not $parser.EndOfData) {
        $fields = $parser.ReadFields()
        $row = $dt.NewRow()
        for ($i = 0; $i -lt $headers.Length; $i++) {
            $h = $headers[$i]
            if ($colMap.Contains($h)) {
                $dbCol = $colMap[$h]
                $val = if ($i -lt $fields.Length -and $null -ne $fields[$i]) { $fields[$i].Trim() } else { "" }
                if ($val -eq "") {
                    $row[$dbCol] = [DBNull]::Value
                } elseif ($intCols -contains $dbCol) {
                    $parsed = 0
                    if ([int]::TryParse($val, [ref]$parsed)) { $row[$dbCol] = $parsed } else { $row[$dbCol] = [DBNull]::Value }
                } elseif ($decCols -contains $dbCol) {
                    $d = [decimal]0
                    if ([decimal]::TryParse($val.Replace(",", "."), [System.Globalization.NumberStyles]::Any, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$d)) {
                        $row[$dbCol] = $d
                    } else { $row[$dbCol] = [DBNull]::Value }
                } elseif ($boolCols -contains $dbCol) {
                    $row[$dbCol] = ($val -in @("1","True","TRUE","VRAI","true"))
                } else {
                    $row[$dbCol] = $val
                }
            }
        }
        [void]$dt.Rows.Add($row)
        $rowCount++
    }
    $parser.Close()

    $bulk = New-Object System.Data.SqlClient.SqlBulkCopy($conn)
    $bulk.DestinationTableName = "dbo.$tableName"
    $bulk.BatchSize = 5000
    $bulk.BulkCopyTimeout = 300
    foreach ($dbCol in $colMap.Values) {
        [void]$bulk.ColumnMappings.Add($dbCol, $dbCol)
    }
    $bulk.WriteToServer($dt)
    $bulk.Close()
    Write-Output "  -> Loaded $rowCount rows into dbo.$tableName"
    Exec-Sql "EXEC dbo.sp_Log_ETL_Step @BatchId='$batchId', @PackageName=N'1_Staging_Load', @TaskName=N'Load $tableName', @TargetTable=N'$tableName', @Status=N'SUCCESS', @RowsRead=$rowCount, @RowsInserted=$rowCount;"
}

function Identity-Map($cols) {
    $m = [ordered]@{}
    foreach ($c in $cols) { $m[$c] = $c }
    return $m
}

# PHASE 1: STAGING
Exec-Sql "DELETE FROM dbo.ETL_Rejected_Records;"
$raw = "C:\DW\clean_data"
$data = "C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_DW_BI_Solution\data"

Load-CsvToStaging "$raw\Clients___24112025081756__3_.csv" "stg_clients" (Identity-Map @("Code","Nom","Adresse","Code_postal","Ville","Pays","E_Mail","Site_Web","Solde","Solde_initial","Registre_de_commerce")) @()
Load-CsvToStaging "$data\dim_region_clean.csv" "stg_region" (Identity-Map @("RegionKey","Ville","CodeDepartement","Departement","Region","Pays","Latitude","Longitude","HasClients")) @("RegionKey") @("Latitude","Longitude") @("HasClients")
# Special decimal/bit staging via temp string or direct: stg_region has DECIMAL/BIT, let's handle via SQL if needed - actually SqlBulkCopy converts string to DECIMAL/BIT automatically!
$prodMap = [ordered]@{
    "Code"="Code"; "Libell"="Libell"; "Libell__ticket_de_caisse"="Libell__ticket_de_caisse";
    "Famille"="Famille"; "Marque"="Marque"; "Prix_d_achat_HT"="Prix_d_achat_HT";
    "Prix_de_vente_HT"="Prix_de_vente_HT"; "Tva"="Tva"; "Prix_de_vente_TTC"="Prix_de_vente_TTC";
    "Quantit"="Quantit"; "Poids__Kg"="Poids__Kg"; "Unit"="Unit"; "D_signation"="D_signation";
    "Observations"="Observations"; "Quantit__d_Alerte"="Quantit__d_Alerte"
}
Load-CsvToStaging "$raw\Produits___24112025081625__2_.csv" "stg_produits" $prodMap @()
Load-CsvToStaging "$raw\ProductBrands.csv" "stg_product_brands" (Identity-Map @("Id","BrandName")) @("Id")
Load-CsvToStaging "$raw\DocumentTypes.csv" "stg_document_types" (Identity-Map @("Id","Name","Label","IconPath","ReportBottomMsg","CanValidate","CanCreate","StockFactor","AllowBlackStock","IsSellType","IsPayable","PayementPriority","StockPriority","IsRefund","IsDeliverable","IsEnabled")) @("Id","StockFactor","PayementPriority","StockPriority")
Load-CsvToStaging "$raw\Documents.csv" "stg_documents" (Identity-Map @("Id","DocumentNumber","DocumentDate","State","TotalHt","TotalNetHt","DiscountPercentage","TotalTva","TotalTtc","Timbre","FinalPrice","IsDelivered","Observation","DocumentType_Id","Transaction_Id","PaymentMode_Id","ProductPriceName_Id","DefaultStock_Id","UserComment","Attachments_Id","DiscountAmount","TotalDiscount","IncludedTaxes","TotalTaxes","TotalExtraTaxes","CreatedDate","CreatedBy","ModifiedDate","ModifiedBy","ValidatedDate","ValidatedBy","Extra","TotalRetenueSurHt","TotalRetenueSurTva","TotalRetenueSurTtc")) @("Id","State","DocumentType_Id","Transaction_Id")
Load-CsvToStaging "$raw\documentItemm.csv" "stg_document_items" (Identity-Map @("Id","DisplayOrder","Description","Quantity","PrixHt","Tva","PrixTotalHt","PrixTotalTtc","DiscountPourcentage","DiscountAmount","Document_Id","ProductStock_Id","ProductPackage_Id","TotalTva","IncludedTaxes","TotalTaxes","SumPrixNetHt","SumQuantityUnit","SumDiscountTotal","SumPrixTotalHt","SumTotalTva","SumIncludedTaxes","SumTotalTaxes","SumPrixTotalTtc","PrixTtc","ForcedPrixTtc","SumPrixNetTtc","Extra","PrixTvc","ProductStockLocation_Id","BenTaxCategory_Id","NerTaxCategory_Id","TtcDiscountPercentage","TtcDiscountAmount")) @("Id","DisplayOrder","Document_Id")
Load-CsvToStaging "$raw\Transactions.csv" "stg_transactions" (Identity-Map @("Id","IsPayed","PayedAmount","IsDestocked","IsRestocked","Company_Id","PaymentDocument_Id","RefundDocument_Id","DestockDocument_Id","RestockDocument_Id","BillingAddressId","ShippingAddressId")) @("Id")
Load-CsvToStaging "$raw\TransactionPayments.csv" "stg_transaction_payments" (Identity-Map @("Id","Amount","Transaction_Id","Payment_Id")) @("Id","Transaction_Id","Payment_Id")
Load-CsvToStaging "$raw\Payment.csv" "stg_payments" (Identity-Map @("Id","Amount","UsedAmount","PaymentDate","Description","Company_Id","PaymentMode_Id","Reference","Extra")) @("Id")
Load-CsvToStaging "$raw\PaymentsList.csv" "stg_payments_list" (Identity-Map @("Id","IsRemoved","Company_Id","Amount","PaymentDate","Reference","Description","PaymentMode_Id","PaymentMethodName","Extra")) @("Id")
Load-CsvToStaging "$raw\CaisseOperations.csv" "stg_caisse_operations" (Identity-Map @("Id","CaisseId","TransactionId","AddedAtUtc","CancelledAtUtc","AddedByUserId","CancelledByUserId","Amount","Status","DepositId","WithdrawalId","PaymentId")) @()
Load-CsvToStaging "$raw\TresoreriePayments.csv" "stg_tresorerie_payments" (Identity-Map @("Id","SalePaymentId","SaleRefundId","Amount","IsPurchase","BankAccountId","CaisseId","CreatedAtUtc","CreatedBy","Removed","ExpenseId")) @()

# PHASE 2: DIMENSIONS
Write-Output "`n=== Loading Dimensions ==="
Exec-Sql @"
SET QUOTED_IDENTIFIER ON;
DELETE FROM dbo.Fact_Ventes_Details;
DELETE FROM dbo.Fact_Reglements_Tresorerie;
DELETE FROM dbo.Fact_Paiements;

-- Dim_Region
INSERT INTO dbo.Dim_Region (RegionKey, Ville, CodeDepartement, Departement, Region, Pays, Latitude, Longitude, HasClients)
SELECT s.RegionKey, CAST(LTRIM(RTRIM(s.Ville)) AS NVARCHAR(100)), CAST(LTRIM(RTRIM(s.CodeDepartement)) AS NVARCHAR(3)),
       CAST(LTRIM(RTRIM(s.Departement)) AS NVARCHAR(100)), CAST(LTRIM(RTRIM(s.Region)) AS NVARCHAR(100)),
       CAST(LTRIM(RTRIM(s.Pays)) AS NVARCHAR(100)), s.Latitude, s.Longitude, s.HasClients
FROM dbo.stg_region s
WHERE s.RegionKey IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.Dim_Region d WHERE d.RegionKey = s.RegionKey);

-- Dim_TypeDocument
INSERT INTO dbo.Dim_TypeDocument (TypeDocId, NomType, Libelle, EstVente, EstPayable, EstRemboursement, DateInsertion)
SELECT s.Id, CAST(LTRIM(RTRIM(s.Name)) AS NVARCHAR(100)), LTRIM(RTRIM(s.Label)),
       CASE WHEN UPPER(LTRIM(RTRIM(s.IsSellType))) IN ('VRAI','1','TRUE') THEN 1 ELSE 0 END,
       CASE WHEN UPPER(LTRIM(RTRIM(s.IsPayable))) IN ('VRAI','1','TRUE') THEN 1 ELSE 0 END,
       CASE WHEN UPPER(LTRIM(RTRIM(s.IsRefund))) IN ('VRAI','1','TRUE') THEN 1 ELSE 0 END,
       GETDATE()
FROM dbo.stg_document_types s
WHERE s.Id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.Dim_TypeDocument d WHERE d.TypeDocId = s.Id);

-- Dim_ModePaiement
INSERT INTO dbo.Dim_ModePaiement (ModePaiementId, NomMode, CodeModeSysteme, DateInsertion)
SELECT x.ModeId, MAX(x.NomMode), MAX(x.CodeSys), GETDATE()
FROM (
    SELECT TRY_CAST(PaymentMode_Id AS INT) AS ModeId,
           ISNULL(NULLIF(LTRIM(RTRIM(PaymentMethodName)),''), N'Mode ' + LTRIM(RTRIM(PaymentMode_Id))) AS NomMode,
           NULLIF(LTRIM(RTRIM(PaymentMethodName)),'') AS CodeSys
    FROM dbo.stg_payments_list WHERE TRY_CAST(PaymentMode_Id AS INT) IS NOT NULL
    UNION ALL
    SELECT TRY_CAST(PaymentMode_Id AS INT), N'Mode ' + LTRIM(RTRIM(PaymentMode_Id)), NULL
    FROM dbo.stg_payments WHERE TRY_CAST(PaymentMode_Id AS INT) IS NOT NULL
    UNION ALL
    SELECT TRY_CAST(PaymentMode_Id AS INT), N'Mode ' + LTRIM(RTRIM(PaymentMode_Id)), NULL
    FROM dbo.stg_documents WHERE TRY_CAST(PaymentMode_Id AS INT) IS NOT NULL
) x
WHERE NOT EXISTS (SELECT 1 FROM dbo.Dim_ModePaiement d WHERE d.ModePaiementId = x.ModeId)
GROUP BY x.ModeId;

-- Dim_Caisse
INSERT INTO dbo.Dim_Caisse (CaisseId, NomCaisse, DateInsertion)
SELECT c.CaisseId, N'Caisse ' + LEFT(c.CaisseId, 8), GETDATE()
FROM (
    SELECT DISTINCT UPPER(LTRIM(RTRIM(CaisseId))) AS CaisseId FROM dbo.stg_caisse_operations WHERE NULLIF(LTRIM(RTRIM(CaisseId)),'') IS NOT NULL
    UNION
    SELECT DISTINCT UPPER(LTRIM(RTRIM(CaisseId))) FROM dbo.stg_tresorerie_payments WHERE NULLIF(LTRIM(RTRIM(CaisseId)),'') IS NOT NULL
) c
WHERE NOT EXISTS (SELECT 1 FROM dbo.Dim_Caisse d WHERE UPPER(LTRIM(RTRIM(d.CaisseId))) = c.CaisseId);

-- Dim_Client
;WITH c AS (
    SELECT LTRIM(RTRIM(Code)) AS CodeClient,
           LTRIM(RTRIM(CASE WHEN CHARINDEX(N'—',Nom)>0 THEN SUBSTRING(Nom,CHARINDEX(N'—',Nom)+1,LEN(Nom)) ELSE Nom END)) AS NomClient,
           LTRIM(RTRIM(Adresse)) AS Adresse, LTRIM(RTRIM(Code_postal)) AS CodePostal,
           LTRIM(RTRIM(Ville)) AS Ville, LTRIM(RTRIM(Pays)) AS Pays, LTRIM(RTRIM(E_Mail)) AS Email,
           ISNULL(TRY_CAST(REPLACE(Solde_initial,',','.') AS DECIMAL(18,3)),0) AS SoldeInitial,
           ROW_NUMBER() OVER (PARTITION BY LTRIM(RTRIM(Code)) ORDER BY Code) AS rn
    FROM dbo.stg_clients WHERE NULLIF(LTRIM(RTRIM(Code)),'') IS NOT NULL
)
INSERT INTO dbo.Dim_Client (CodeClient, NomClient, Adresse, CodePostal, Ville, Pays, Email, SoldeInitial, DateInsertion)
SELECT c.CodeClient, c.NomClient, c.Adresse, c.CodePostal, c.Ville, c.Pays, c.Email, c.SoldeInitial, GETDATE()
FROM c WHERE c.rn = 1 AND NOT EXISTS (SELECT 1 FROM dbo.Dim_Client d WHERE d.CodeClient = c.CodeClient);

-- Dim_Produit
;WITH p AS (
    SELECT LTRIM(RTRIM(Code)) AS CodeProduit,
           COALESCE(NULLIF(LTRIM(RTRIM(D_signation)),''), NULLIF(LTRIM(RTRIM(Libell)),''), N'Produit sans nom') AS Designation,
           ISNULL(NULLIF(LTRIM(RTRIM(Famille)),''),N'Non classé') AS Famille,
           ISNULL(NULLIF(LTRIM(RTRIM(Marque)),''),N'Sans marque') AS Marque,
           TRY_CAST(REPLACE(Prix_d_achat_HT,',','.') AS DECIMAL(18,3)) AS PrixAchatHT,
           TRY_CAST(REPLACE(Prix_de_vente_HT,',','.') AS DECIMAL(18,3)) AS PrixVenteHT,
           TRY_CAST(REPLACE(Tva,',','.') AS DECIMAL(18,2)) AS TauxTVA,
           TRY_CAST(REPLACE(Prix_de_vente_TTC,',','.') AS DECIMAL(18,3)) AS PrixVenteTTC,
           ISNULL(NULLIF(LTRIM(RTRIM(Unit)),''),N'Unité') AS Unite,
           ROW_NUMBER() OVER (PARTITION BY LTRIM(RTRIM(Code)) ORDER BY Code) AS rn
    FROM dbo.stg_produits WHERE NULLIF(LTRIM(RTRIM(Code)),'') IS NOT NULL
)
INSERT INTO dbo.Dim_Produit (CodeProduit, Designation, Famille, Marque, PrixAchatHT, PrixVenteHT, TauxTVA, PrixVenteTTC, Unite, DateInsertion)
SELECT p.CodeProduit, p.Designation, p.Famille, p.Marque, p.PrixAchatHT, p.PrixVenteHT, p.TauxTVA, p.PrixVenteTTC, p.Unite, GETDATE()
FROM p WHERE p.rn = 1 AND NOT EXISTS (SELECT 1 FROM dbo.Dim_Produit d WHERE d.CodeProduit = p.CodeProduit);

EXEC dbo.sp_Enrich_Dimensions_After_SSIS @BatchId='$batchId';
"@
Write-Output "Dimensions loaded and enriched."

# PHASE 3: FACTS
Write-Output "`n=== Loading Facts ==="
Exec-Sql @"
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;

DECLARE @NA_Client INT = (SELECT MIN(ClientKey) FROM dbo.Dim_Client WHERE CodeClient = N'N/A');
DECLARE @NA_Prod   INT = (SELECT MIN(ProduitKey) FROM dbo.Dim_Produit WHERE CodeProduit = N'N/A');
DECLARE @NA_Mode   INT = (SELECT MIN(ModePaiementKey) FROM dbo.Dim_ModePaiement WHERE ModePaiementId = 0);
DECLARE @NA_Type   INT = (SELECT MIN(TypeDocKey) FROM dbo.Dim_TypeDocument WHERE TypeDocId = -1);
DECLARE @NA_Caisse INT = (SELECT MIN(CaisseKey) FROM dbo.Dim_Caisse WHERE CaisseId = N'00000000-0000-0000-0000-000000000000');

-- 1. Log excluded/non-product/draft/purchase document_items to ETL_Rejected_Records
;WITH doc_calc AS (
    SELECT d.Id AS DocumentId, ISNULL(d.State,0) AS State, d.DocumentType_Id AS TypeDocId,
           CASE WHEN UPPER(LTRIM(RTRIM(dt.IsSellType))) IN ('VRAI','1','TRUE') THEN 1 ELSE 0 END AS IsSellType
    FROM dbo.stg_documents d LEFT JOIN dbo.stg_document_types dt ON dt.Id = d.DocumentType_Id
)
INSERT INTO dbo.ETL_Rejected_Records (BatchId, PackageName, SourceStage, BusinessKey, RejectReason, RawPayload)
SELECT '$batchId', N'3_Facts_Load', N'stg_document_items', CAST(di.Id AS NVARCHAR(200)),
       CASE WHEN NULLIF(LTRIM(RTRIM(di.ProductStock_Id)),'') IS NULL THEN N'Non-product HTML layout/header line'
            WHEN dc.IsSellType = 0 THEN N'Supplier purchase document excluded from Sales fact'
            WHEN dc.State = 0 THEN N'Draft document (State=0) excluded'
            ELSE N'Quote/Order (non-invoiced) excluded' END,
       LEFT(dbo.fn_EnleverHtml(di.Description), 500)
FROM dbo.stg_document_items di
INNER JOIN doc_calc dc ON dc.DocumentId = di.Document_Id
WHERE NULLIF(LTRIM(RTRIM(di.ProductStock_Id)),'') IS NULL OR dc.IsSellType = 0 OR dc.State = 0 OR dc.TypeDocId NOT IN (1,4,5,6,7);

-- 2. Load Fact_Ventes_Details
;WITH bl_invoiced AS (
    SELECT DISTINCT SUBSTRING(LTRIM(RTRIM(dbo.fn_EnleverHtml(Description))), CHARINDEX(N'BL', dbo.fn_EnleverHtml(Description)), 9) AS BLNum
    FROM dbo.stg_document_items
    WHERE ProductStock_Id IS NULL AND dbo.fn_EnleverHtml(Description) LIKE N'%Bon de livraison BL%'
),
prod_dedup AS (
    SELECT ProduitKey, DesignationNormalisee, PrixAchatHT,
           ROW_NUMBER() OVER (PARTITION BY DesignationNormalisee ORDER BY EstCatalogue DESC, ProduitKey) AS rn
    FROM dbo.Dim_Produit WHERE DesignationNormalisee IS NOT NULL AND DesignationNormalisee <> N''
),
doc_calc AS (
    SELECT d.Id AS DocumentId, LTRIM(RTRIM(d.DocumentNumber)) AS DocumentNumber,
           TRY_CONVERT(DATE, LEFT(d.DocumentDate, CHARINDEX(' ', d.DocumentDate + ' ') - 1), 101) AS DocDate,
           ISNULL(d.State, 0) AS StatutDocument, d.DocumentType_Id AS TypeDocId, d.Transaction_Id AS TransactionId,
           ISNULL(TRY_CAST(t.Company_Id AS INT), -1) AS CompanyId, ISNULL(TRY_CAST(d.PaymentMode_Id AS INT), 0) AS PaymentModeId,
           CASE WHEN UPPER(LTRIM(RTRIM(dt.IsSellType))) IN ('VRAI','1','TRUE') THEN 1 ELSE 0 END AS IsSellType,
           CASE WHEN UPPER(LTRIM(RTRIM(dt.IsRefund))) IN ('VRAI','1','TRUE') THEN -1 ELSE 1 END AS Signe,
           CASE WHEN d.DocumentType_Id = 5 AND bi.BLNum IS NOT NULL THEN 1 ELSE 0 END AS EstBLDejaFacture,
           CASE WHEN TRY_CAST(REPLACE(d.TotalHt,',','.') AS DECIMAL(18,4)) > 0
                     AND ABS(TRY_CAST(REPLACE(d.TotalNetHt,',','.') AS DECIMAL(18,4)) - TRY_CAST(REPLACE(d.TotalHt,',','.') AS DECIMAL(18,4))) > 0.01
                THEN TRY_CAST(REPLACE(d.TotalNetHt,',','.') AS DECIMAL(18,6)) / TRY_CAST(REPLACE(d.TotalHt,',','.') AS DECIMAL(18,6))
                ELSE 1.0 END AS DocDiscountRatio
    FROM dbo.stg_documents d
    LEFT JOIN dbo.stg_transactions t ON t.Id = d.Transaction_Id
    LEFT JOIN dbo.stg_document_types dt ON dt.Id = d.DocumentType_Id
    LEFT JOIN bl_invoiced bi ON bi.BLNum = LTRIM(RTRIM(d.DocumentNumber))
)
INSERT INTO dbo.Fact_Ventes_Details (
    DocumentItemId, DocumentId, DocumentNumber, DateKey, ClientKey, ProduitKey, TypeDocKey,
    Quantite, PrixUnitaireHT, MontantBrutHT, TauxRemise, MontantRemise, MontantNetHT,
    TauxTVA, MontantTVA, MontantTTC, MargeBrute, TransactionId, ModePaiementKey,
    StatutDocument, EstBLDejaFacture, EstChiffreAffairesValide, DateInsertion
)
SELECT
    CAST(di.Id AS NVARCHAR(100)), CAST(dc.DocumentId AS NVARCHAR(100)), dc.DocumentNumber,
    ISNULL(dd.DateKey, -1), ISNULL(cl.ClientKey, @NA_Client), ISNULL(pr.ProduitKey, @NA_Prod), ISNULL(td.TypeDocKey, @NA_Type),
    CAST(dc.Signe * ISNULL(TRY_CAST(REPLACE(di.Quantity,',','.') AS DECIMAL(18,3)), 0) AS DECIMAL(18,3)),
    CAST(ISNULL(TRY_CAST(REPLACE(di.PrixHt,',','.') AS DECIMAL(18,3)), 0) AS DECIMAL(18,3)),
    CAST(dc.Signe * ISNULL(TRY_CAST(REPLACE(di.Quantity,',','.') AS DECIMAL(18,3)), 0) * ISNULL(TRY_CAST(REPLACE(di.PrixHt,',','.') AS DECIMAL(18,3)), 0) AS DECIMAL(18,3)),
    CAST(ISNULL(TRY_CAST(REPLACE(di.DiscountPourcentage,',','.') AS DECIMAL(18,2)), 0) AS DECIMAL(18,2)),
    CAST((dc.Signe * ISNULL(TRY_CAST(REPLACE(di.Quantity,',','.') AS DECIMAL(18,3)), 0) * ISNULL(TRY_CAST(REPLACE(di.PrixHt,',','.') AS DECIMAL(18,3)), 0))
       - (dc.Signe * ROUND(ISNULL(TRY_CAST(REPLACE(di.PrixTotalHt,',','.') AS DECIMAL(18,4)), 0) * dc.DocDiscountRatio, 3)) AS DECIMAL(18,3)),
    CAST(dc.Signe * ROUND(ISNULL(TRY_CAST(REPLACE(di.PrixTotalHt,',','.') AS DECIMAL(18,4)), 0) * dc.DocDiscountRatio, 3) AS DECIMAL(18,3)),
    CAST(ISNULL(TRY_CAST(REPLACE(di.Tva,',','.') AS DECIMAL(18,2)), 0) AS DECIMAL(18,2)),
    CAST(dc.Signe * ROUND(ISNULL(TRY_CAST(REPLACE(di.TotalTva,',','.') AS DECIMAL(18,4)), 0) * dc.DocDiscountRatio, 3) AS DECIMAL(18,3)),
    CAST(dc.Signe * ROUND(ISNULL(TRY_CAST(REPLACE(di.PrixTotalTtc,',','.') AS DECIMAL(18,4)), 0) * dc.DocDiscountRatio, 3) AS DECIMAL(18,3)),
    CASE WHEN pr.PrixAchatHT IS NULL THEN NULL
         ELSE CAST((dc.Signe * ROUND(ISNULL(TRY_CAST(REPLACE(di.PrixTotalHt,',','.') AS DECIMAL(18,4)), 0) * dc.DocDiscountRatio, 3))
              - (dc.Signe * ISNULL(TRY_CAST(REPLACE(di.Quantity,',','.') AS DECIMAL(18,3)), 0) * pr.PrixAchatHT) AS DECIMAL(18,3)) END,
    dc.TransactionId, ISNULL(mp.ModePaiementKey, @NA_Mode), dc.StatutDocument, dc.EstBLDejaFacture,
    CASE WHEN dc.IsSellType = 1 AND dc.StatutDocument = 1 AND dc.EstBLDejaFacture = 0 AND (dc.TypeDocId IN (1,4,6,7) OR dc.TypeDocId = 5) THEN 1 ELSE 0 END,
    GETDATE()
FROM dbo.stg_document_items di
INNER JOIN doc_calc dc ON dc.DocumentId = di.Document_Id
LEFT JOIN dbo.Dim_Date dd ON dd.FullDate = dc.DocDate
LEFT JOIN dbo.Dim_Client cl ON cl.CompanyId = dc.CompanyId
LEFT JOIN dbo.Dim_TypeDocument td ON td.TypeDocId = dc.TypeDocId
LEFT JOIN dbo.Dim_ModePaiement mp ON mp.ModePaiementId = dc.PaymentModeId
LEFT JOIN prod_dedup pr ON pr.DesignationNormalisee = dbo.fn_NormaliserTexteProduit(di.Description) AND pr.rn = 1
WHERE NULLIF(LTRIM(RTRIM(di.ProductStock_Id)),'') IS NOT NULL AND dc.IsSellType = 1 AND dc.StatutDocument = 1 AND dc.TypeDocId IN (1,4,5,6,7);

-- 3. Load Fact_Reglements_Tresorerie (Zero double-counting between TresoreriePayments and CaisseOperations)
;WITH co_dedup AS (
    SELECT UPPER(LTRIM(RTRIM(PaymentId))) AS PaymentId, MAX(UPPER(LTRIM(RTRIM(CaisseId)))) AS CaisseId,
           MAX(CASE WHEN NULLIF(LTRIM(RTRIM(CancelledAtUtc)),'') IS NOT NULL THEN 1 ELSE 0 END) AS IsCancelled
    FROM dbo.stg_caisse_operations GROUP BY UPPER(LTRIM(RTRIM(PaymentId)))
)
INSERT INTO dbo.Fact_Reglements_Tresorerie (
    DateKey, CaisseKey, ModePaiementKey, Montant, TypeOperation, DateInsertion,
    TreasuryPaymentId, SalePaymentId, ClientKey, SensFlux, EstAchat, EstOperationCaisse,
    EstSupprime, DescriptionPaiement, ReferencePaiement, CreatedByUserId
)
SELECT
    ISNULL(dd.DateKey, -1), ISNULL(ca.CaisseKey, @NA_Caisse), ISNULL(mp.ModePaiementKey, @NA_Mode),
    CAST(ISNULL(TRY_CAST(REPLACE(t.Amount,',','.') AS DECIMAL(18,3)), 0) AS DECIMAL(18,3)),
    CASE WHEN UPPER(LTRIM(RTRIM(t.IsPurchase))) IN ('1','TRUE','VRAI') THEN N'Achat (Décaissement)' ELSE N'Vente (Encaissement)' END,
    GETDATE(),
    UPPER(LTRIM(RTRIM(t.Id))), TRY_CAST(t.SalePaymentId AS INT), ISNULL(cl.ClientKey, @NA_Client),
    CASE WHEN UPPER(LTRIM(RTRIM(t.IsPurchase))) IN ('1','TRUE','VRAI') OR ISNULL(TRY_CAST(REPLACE(t.Amount,',','.') AS DECIMAL(18,3)), 0) < 0 THEN N'Décaissement' ELSE N'Encaissement' END,
    CASE WHEN UPPER(LTRIM(RTRIM(t.IsPurchase))) IN ('1','TRUE','VRAI') THEN 1 ELSE 0 END,
    CASE WHEN co.PaymentId IS NOT NULL THEN 1 ELSE 0 END,
    CASE WHEN UPPER(LTRIM(RTRIM(t.Removed))) IN ('1','TRUE','VRAI') OR ISNULL(co.IsCancelled,0) = 1 THEN 1 ELSE 0 END,
    LEFT(COALESCE(NULLIF(LTRIM(RTRIM(p.Description)),''), NULLIF(LTRIM(RTRIM(pl.Description)),''), N'Opération trésorerie'), 500),
    LEFT(COALESCE(NULLIF(LTRIM(RTRIM(p.Reference)),''), NULLIF(LTRIM(RTRIM(pl.Reference)),'')), 255),
    TRY_CAST(t.CreatedBy AS INT)
FROM dbo.stg_tresorerie_payments t
LEFT JOIN co_dedup co ON co.PaymentId = UPPER(LTRIM(RTRIM(t.Id)))
LEFT JOIN dbo.stg_payments p ON p.Id = TRY_CAST(t.SalePaymentId AS INT)
LEFT JOIN dbo.stg_payments_list pl ON pl.Id = TRY_CAST(t.SalePaymentId AS INT)
LEFT JOIN dbo.Dim_Date dd ON dd.FullDate = TRY_CONVERT(DATE, LEFT(t.CreatedAtUtc, CHARINDEX(' ', t.CreatedAtUtc + ' ') - 1), 101)
LEFT JOIN dbo.Dim_Caisse ca ON ca.CaisseId = ISNULL(NULLIF(UPPER(LTRIM(RTRIM(COALESCE(t.CaisseId, co.CaisseId)))), ''), N'00000000-0000-0000-0000-000000000000')
LEFT JOIN dbo.Dim_ModePaiement mp ON mp.ModePaiementId = COALESCE(TRY_CAST(p.PaymentMode_Id AS INT), TRY_CAST(pl.PaymentMode_Id AS INT), 0)
LEFT JOIN dbo.Dim_Client cl ON cl.CompanyId = CASE WHEN UPPER(LTRIM(RTRIM(t.IsPurchase))) IN ('1','TRUE','VRAI') THEN -1 ELSE COALESCE(TRY_CAST(p.Company_Id AS INT), TRY_CAST(pl.Company_Id AS INT), -1) END;

-- 4. Load Fact_Paiements (100% of Payment.csv: pre-treasury + treasury payments)
;WITH pay_type AS (
    SELECT tp.Payment_Id,
           MAX(CASE WHEN UPPER(LTRIM(RTRIM(dt.IsSellType))) IN ('FAUX','0','FALSE') THEN 1 ELSE 0 END) AS IsPurchTx
    FROM dbo.stg_transaction_payments tp
    INNER JOIN dbo.stg_documents d ON d.Transaction_Id = tp.Transaction_Id
    INNER JOIN dbo.stg_document_types dt ON dt.Id = d.DocumentType_Id
    GROUP BY tp.Payment_Id
),
pay_calc AS (
    SELECT p.Id AS PaymentId,
           TRY_CONVERT(DATE, LEFT(p.PaymentDate, CHARINDEX(' ', p.PaymentDate + ' ') - 1), 103) AS PayDate,
           CASE WHEN t.Id IS NOT NULL THEN CASE WHEN UPPER(LTRIM(RTRIM(t.IsPurchase))) IN ('1','TRUE','VRAI') THEN 1 ELSE 0 END ELSE ISNULL(pt.IsPurchTx,0) END AS IsPurch,
           ISNULL(TRY_CAST(p.Company_Id AS INT), -1) AS RawCompanyId,
           COALESCE(TRY_CAST(p.PaymentMode_Id AS INT), TRY_CAST(pl.PaymentMode_Id AS INT), 0) AS ModeId,
           CAST(ISNULL(TRY_CAST(REPLACE(p.Amount,',','.') AS DECIMAL(18,3)), 0) AS DECIMAL(18,3)) AS Montant,
           CAST(ISNULL(TRY_CAST(REPLACE(p.UsedAmount,',','.') AS DECIMAL(18,3)), 0) AS DECIMAL(18,3)) AS MontantUtilise,
           CASE WHEN t.Id IS NOT NULL THEN 1 ELSE 0 END AS EstDansTresorerie,
           CASE WHEN UPPER(LTRIM(RTRIM(t.Removed))) IN ('1','TRUE','VRAI') OR UPPER(LTRIM(RTRIM(pl.IsRemoved))) IN ('1','TRUE','VRAI') THEN 1 ELSE 0 END AS EstSupprime,
           LEFT(LTRIM(RTRIM(p.Description)), 500) AS Description,
           LEFT(LTRIM(RTRIM(p.Reference)), 255) AS Reference
    FROM dbo.stg_payments p
    LEFT JOIN dbo.stg_tresorerie_payments t ON TRY_CAST(t.SalePaymentId AS INT) = p.Id
    LEFT JOIN dbo.stg_payments_list pl ON pl.Id = p.Id
    LEFT JOIN pay_type pt ON pt.Payment_Id = p.Id
)
INSERT INTO dbo.Fact_Paiements (
    PaymentId, DateKey, ClientKey, ModePaiementKey, Montant, MontantUtilise,
    EstAchat, TypePaiement, EstDansTresorerie, EstSupprime, Description, Reference, DateInsertion
)
SELECT
    pc.PaymentId, ISNULL(dd.DateKey, -1), ISNULL(cl.ClientKey, @NA_Client), ISNULL(mp.ModePaiementKey, @NA_Mode),
    pc.Montant, pc.MontantUtilise, pc.IsPurch,
    CASE WHEN pc.IsPurch = 1 THEN N'Paiement Fournisseur' ELSE N'Encaissement Client' END,
    pc.EstDansTresorerie, pc.EstSupprime, pc.Description, pc.Reference, GETDATE()
FROM pay_calc pc
LEFT JOIN dbo.Dim_Date dd ON dd.FullDate = pc.PayDate
LEFT JOIN dbo.Dim_Client cl ON cl.CompanyId = CASE WHEN pc.IsPurch = 1 THEN -1 ELSE pc.RawCompanyId END
LEFT JOIN dbo.Dim_ModePaiement mp ON mp.ModePaiementId = pc.ModeId;

-- Log final fact counts
INSERT INTO dbo.ETL_Execution_Log (BatchId, PackageName, TaskName, TargetTable, Status, RowsInserted, Notes)
SELECT '$batchId', N'3_Facts_Load', N'Fact Load Summary', t.name, N'SUCCESS', SUM(p.rows), N'Loaded cleanly'
FROM sys.tables t INNER JOIN sys.schemas s ON t.schema_id = s.schema_id INNER JOIN sys.partitions p ON t.object_id = p.object_id AND p.index_id IN (0,1)
WHERE s.name = 'dbo' AND t.name LIKE 'Fact_%' GROUP BY t.name;
"@

$conn.Close()
Write-Output "=== Pharmacy DW ETL Batch Complete! ==="
