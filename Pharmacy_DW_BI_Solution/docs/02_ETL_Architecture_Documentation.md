# 02 — ETL Architecture & SSIS Implementation Documentation

**Output Solution:** `C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_DW_BI_Solution\ssis\Pharmacy_DW_ETL.sln`  
**Database:** `BALKIS\MSSQLSERVER01` / `dw_nadine`

---

## 1. End-to-End Architecture

```
  C:\DW\clean_data\*.csv (12 raw UTF-8 files) + data\dim_region_clean.csv
                  │
                  ▼  [Package 1: 1_Staging_Load.dtsx]
                     Truncate → Flat File Source → Derived Column (TRIM & NULL)
                     → Conditional Split (Valid Key vs ETL_Rejected_Records) → OLE DB Dest
                  │
                  ▼  [Package 2: 2_Dimensions_Load.dtsx]
                     OLE DB Source (dedup/clean) → Lookup (No-Match Redirect) → Dim_*
                     → sp_Enrich_Dimensions_After_SSIS (SCD1, RegionKey, Client Comptoir,
                       non-catalog sold SKUs with NULL cost)
                  │
                  ▼  [Package 3: 3_Facts_Load.dtsx]
                     Clear Facts → OLE DB Source (grain & anti-double-count logic)
                     → Conditional Split (Sales vs Rejected/Excluded → ETL_Rejected_Records)
                     → Lookups (Date, Client, Product, TypeDoc, ModePaiement, Caisse)
                     → Derived Column (Margin & Fallback Keys) → Fact_*
                  │
                  ▼
     [Audit & Validation: dbo.ETL_Execution_Log & sql/06_validate_dw.sql]
```

---

## 2. Package Breakdown

### 2.1 `0_Master_ETL.dtsx` (Orchestrator)
- Strict sequential orchestration using Precedence Constraints:
  1. `SQL_Log_Batch_Start` — clears prior batch rejects and logs `RUNNING` in `dbo.ETL_Execution_Log`.
  2. `EPT_1_Staging_Load` → `EPT_2_Dimensions_Load` → `EPT_3_Facts_Load`.
  3. `SQL_Log_Batch_Success` — records `SUCCESS`.

### 2.2 `1_Staging_Load.dtsx` (13 Data Flow Tasks)
- **Pre-step:** `SQL_Truncate_All_Staging` truncates all 13 `dbo.stg_*` tables for full idempotency/rerunnability.
- **Per-table Data Flow (`DFT_stg_*`):**
  - `FF_Source`: UTF-8 (`CodePage=65001`), text qualifier `"` (`_x0022_`), `RetainNulls=True`.
  - `DC_Trim_Normalize` (`Derived Column`): trims leading/trailing whitespace and normalizes empty strings to `NULL`.
  - `CS_Valid_Check` (`Conditional Split`): verifies non-null business key (`Code`, `Id`, `RegionKey`); invalid rows route through `DC_Reject_Meta` to `dbo.ETL_Rejected_Records`.
  - `OLE_Dest`: FastLoad (`TABLOCK, CHECK_CONSTRAINTS`) to `dbo.stg_*`.
- **Post-step:** `SQL_Log_Staging_Counts` logs exact staged row counts to `dbo.ETL_Execution_Log`.

### 2.3 `2_Dimensions_Load.dtsx` (6 Data Flow Tasks + SCD/Enrichment)
- Clears Fact tables cleanly before dimension refresh, then runs 6 parallel Data Flow Tasks:
  - `DFT_Load_Dim_Region`, `DFT_Load_Dim_TypeDocument`, `DFT_Load_Dim_ModePaiement`, `DFT_Load_Dim_Caisse`, `DFT_Load_Dim_Client`, `DFT_Load_Dim_Produit`.
  - Each uses `OLE_Src` → `LKP_Check_Existing` (`NoMatchBehavior = Redirect`) → `OLE_Dest` to insert only new business keys.
- `SQL_Enrich_Dimensions_After_SSIS` executes `dbo.sp_Enrich_Dimensions_After_SSIS`:
  - Applies SCD Type 1 updates to `Dim_Client` (stripping numeric anonymization prefixes `N. Client particulier — `, parsing `Solde`/`SoldeInitial`, resolving `RegionKey` via `Dim_Region.Ville`, classifying `SegmentClient`).
  - Inserts `CL0002` (`Client Comptoir (Passager POS)`, `CompanyId = 2`) and unexported Sell `Company_Id` stubs so 100% of sales resolve without collapsing into a single `N/A` bucket.
  - Updates `Dim_Produit` catalog prices/stock, sets `DesignationNormalisee` via `dbo.fn_NormaliserTexteProduit`, and registers sold items absent from the catalog CSV with `EstCatalogue = 0` and **`PrixAchatHT = NULL`** (never inventing purchase cost).
  - Classifies `Dim_TypeDocument.CategorieDocument` and maps `Dim_ModePaiement` French labels (`Chèque`, `Carte Bancaire`, `Crédit Client`, `Espèces`, `Jetons / Bon`).

### 2.4 `3_Facts_Load.dtsx` (3 Fact Data Flow Tasks)
- **Pre-step:** `SQL_Clear_Facts` truncates `Fact_Ventes_Details`, `Fact_Reglements_Tresorerie`, and `Fact_Paiements`.
- **`DFT_Load_Fact_Ventes_Details`:**
  - `OLE_Src_Sales_Lines`: joins `stg_document_items`, `stg_documents`, `stg_transactions`, `stg_document_types`; flags `EstBLDejaFacture = 1` for the `861` `BonLivraison` documents consolidated into invoices; computes `DocDiscountRatio` (`TotalNetHt / TotalHt`) when document-level discounts exist; applies `-1` sign for refunds (`AvoirClient`, `BonRetour`).
  - `CS_Valid_Sales_Vs_Excluded`: splits valid commercial sales lines (`29,746` rows) from excluded rows (`8,959` rows: `1,038` non-product HTML layout lines, supplier purchases, drafts, quotes), logging excluded rows into `dbo.ETL_Rejected_Records`.
  - 5 `Lookup` transforms (`LKP_Dim_Date`, `LKP_Dim_Client`, `LKP_Dim_TypeDocument`, `LKP_Dim_ModePaiement`, `LKP_Dim_Produit`) + `DC_Compute_Margin_And_Keys` (`MargeBrute = NULL` when `PrixAchatHT IS NULL`).
- **`DFT_Load_Fact_Reglements_Tresorerie`:**
  - Joins `stg_tresorerie_payments` (`10,280` rows) to deduplicated `stg_caisse_operations` (`PaymentId = Id`) and `stg_payments`/`stg_payments_list` (`SalePaymentId = Id`). Eliminates 100% of Caisse/Treasury double-counting while preserving `EstOperationCaisse`, `EstSupprime`, `ClientKey`, and `ModePaiementKey`.
- **`DFT_Load_Fact_Paiements`:**
  - Loads all `10,899` rows from `stg_payments`, capturing both the `719` pre-treasury customer collections (`2024-09-30`–`2024-10-11`) and `9,679` treasury-linked customer receipts (`Total = 941,536.58`), plus `501` supplier payments (`685,658.66`).

---

## 3. Validation & Execution Notes

- **SSIS Package Validation (`DTExec.exe /Validate`):** `1_Staging_Load.dtsx`, `2_Dimensions_Load.dtsx`, and `3_Facts_Load.dtsx` all passed `DTExec.exe /Validate` with **`DTSER_SUCCESS (0)` and zero warnings**.
- **Runtime Limitation:** Standalone CLI execution (`DTExec.exe` without `/Validate`) returned `0xC000F427` because Integration Services Standard Edition runtime is not installed outside Visual Studio SSDT on this workstation.
- **How to Execute:**
  - **In Visual Studio (SSDT):** Open `ssis/Pharmacy_DW_ETL.sln` and run `0_Master_ETL.dtsx` (`F5`).
  - **Via PowerShell ETL Runner (used to populate & validate `dw_nadine`):** Run `powershell -ExecutionPolicy Bypass -File ssis/run_etl_pipeline.ps1`.
