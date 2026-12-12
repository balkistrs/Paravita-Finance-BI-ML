# Paravita – Finance & Treasury: Data Warehouse, Power BI and Machine Learning

Finance axis of the group project **Data-Driven Management of a Parapharmacy** (ESPRIT).
Author: **Balkis Trabelsi**.

The goal is to help the administrator of the Paravita parapharmacy answer one question:
**where does the money come from, and where is it at risk?**

## Pipeline

```
CSV exports  →  SSIS (staging → dimensions → facts)  →  SQL Server data warehouse (star schema)
             →  Python notebook (supervised + unsupervised ML)  →  Power BI dashboard (8 pages)
```

| Folder | Content |
|---|---|
| `Pharmacy_DW_BI_Solution/ssis/` | SSIS project `Pharmacy_DW_ETL` (master package + staging, dimensions and facts packages) |
| `Pharmacy_DW_BI_Solution/sql/` | SQL scripts of the data warehouse |
| `Pharmacy_DW_BI_Solution/powerbi/` | Power BI project (`.pbip`: report + semantic model in TMDL) and the `.pbix` file |
| `Pharmacy_DW_BI_Solution/notebook/` | Machine-learning notebooks (`Trabelsi_balkis.ipynb`, `projet-ml_complet_finance_corrige.ipynb`) |
| `Pharmacy_DW_BI_Solution/docs/` | Technical documentation, data dictionary, summary PDFs and demo video |
| `Pharmacy_DW_BI_Solution/Captures_Charts_BI/` | Screenshots of the dashboard charts |
| `Pharmacy_DW_BI_Solution/django_ecommerce/` | Django web portal (catalogue, invoices, BI and ML pages) |
| `Pharmacy_PowerBI_Python_Project/` | Python charts and scripts used with Power BI |
| `bipartite_bi_platform/` | Web BI platform prototype (Flask/Dash, Docker) |

## Power BI dashboard

| Page | Business question |
|---|---|
| 01 Executive Overview | How is the pharmacy doing? |
| 02 Product Analytics | Which products make the money? |
| 03 Customer & Geo | Who buys, and where? |
| 04 Treasury & Cash | Where does the cash go? |
| 05 Financial Diagnostics | Are we paid for what we sell? |
| 07 Sales Forecast (ML) | What will we sell, which products to push? |
| 08 Segments (ML) | What kinds of sales do we have? |
| 09 Collections & Cash (ML) | Who will not pay? How much cash next week? |

## Machine learning: models and choices

Selection rule (same for every objective): beat a simple baseline by at least 3 points,
no overfitting, total within ±10 % for forecasts, and the simplest model when scores are close.
Models are chosen on cross-validation and confirmed once on a test set.

### Supervised

| Objective | Type | Chosen model | Result |
|---|---|---|---|
| Profitable products | Classification | Logistic Regression | Macro F1 70.9 % · AUC 0.77 |
| Unpaid credit sales | Classification | Gradient Boosting | Macro F1 95.4 % · Recall 91.9 % |
| Revenue forecast | Regression | Ridge | WAPE per family 6.0 % · R² 0.71 |
| Daily cash-in | Regression | Seasonal naive rule | WAPE 35.5 % per day (14 % per week) |

Models compared for each objective: simple rule, KNN, CART, Random Forest, Gradient Boosting,
plus Logistic Regression and Naive Bayes (classification) or Ridge and Gradient Boosting L1 (regression).

### Unsupervised

| Method | Use | Result |
|---|---|---|
| K-Means (k = 5), compared with hierarchical clustering and DBSCAN | Sales segments | Large invoices: 6 % of documents, 52 % of revenue |
| DBSCAN | Anomaly detection | 1,085 atypical documents to audit |
| Apriori (brand level) | Products bought together | 441 rules on 4,028 baskets |
| PCA | Visualisation | 2 components ≈ 68 % of the variance |

## How to run

1. Run the SSIS master package (`Pharmacy_DW_BI_Solution/ssis/`) to load the data warehouse on SQL Server.
2. Open `Pharmacy_DW_BI_Solution/powerbi/Pharmacy_Financial_BI.pbip` in Power BI Desktop and click **Refresh**.
3. Open the notebook in Jupyter or Kaggle and run all cells.

## Limits

8 months of data (Sep 2024 – Apr 2025), anonymized customer data, purchase cost known for 83.8 % of revenue.
