# Pharmacy_PowerBI_Python_Project — Power BI Desktop 100 % Python (`pythonVisual`) + Portail Web

Ce **nouveau projet indépendant** reprend l'intégralité du cockpit BI & ML (`dw_nadine`, XGBoost, K-Means, ACP, Stress-Test Remise, Étude de Faille), mais avec **tous les graphiques codés en Python (`matplotlib` + `pandas`)** :
1. **Dans Power BI Desktop (`powerbi_python/Pharmacy_Python_BI.pbip`) :** 5 pages contenant **12 visuels Python natifs (`visualType: "pythonVisual"`)** — chaque graphique affiche son script Python directement dans l'éditeur Python de Power BI Desktop.
2. **En exécution Python directe (`python_charts/*.py`) & sur le web (`web_portal/app.py`, port `8070` / Django `/finance/python-bi/`) :** éditez n'importe quel fichier `.py`, exécutez-le, et le graphique se met à jour instantanément.

## Configuration Python dans Power BI Desktop (1 seule fois)
Dans Power BI Desktop → **`Fichier → Options et paramètres → Options → Script Python`** :
- **Répertoire de base Python détecté :**
  `C:\Users\balki\AppData\Local\Microsoft\WindowsApps\PythonSoftwareFoundation.Python.3.11_qbz5n2kfra8p0`
- Bibliothèques vérifiées sur ce poste : `matplotlib 3.10.0`, `seaborn 0.13.2`, `pandas 2.3.3`, `scikit-learn 1.9.0`.

## Commandes
```powershell
python scripts/build_python_pbip.py          # Extrait dw_nadine + génère le .pbip + rend les 12 PNG
python -m unittest discover -s tests -v      # Tests complets
python web_portal/app.py                     # Portail autonome sur http://127.0.0.1:8070
```
