"""
Construit le projet Power BI Desktop 100 % Python (`Pharmacy_Python_BI.pbip`)
et exécute tous les scripts `python_charts/*.py` pour générer les rendus PNG.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import shutil
import sys
import uuid

import pandas as pd

NEW_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(NEW_ROOT))

from python_charts.catalog import CHARTS_SPECS, export_standalone_py_files
from scripts.extract_and_prepare import DATA_DIR, extract_all

LEGACY_PBI = NEW_ROOT.parent / 'Pharmacy_DW_BI_Solution' / 'powerbi'
OUT_PBI = NEW_ROOT / 'powerbi_python'
SM_DIR = OUT_PBI / 'Pharmacy_Python_BI.SemanticModel'
REP_DIR = OUT_PBI / 'Pharmacy_Python_BI.Report'
RENDERED_DIR = DATA_DIR / 'rendered'

TABLES_SPEC = [
    ('BI_Monthly', 'bi_monthly.csv'),
    ('BI_Products_Families', 'bi_products_families.csv'),
    ('BI_Geography', 'bi_geography.csv'),
    ('BI_Top_Customers', 'bi_top_customers.csv'),
    ('BI_Caisse_IO', 'bi_caisse_io.csv'),
    ('BI_Audit_Rules', 'bi_audit_rules.csv'),
    ('ML_Supervised', 'ml_supervised.csv'),
    ('ML_Clustering_PCA', 'ml_clustering_pca.csv'),
    ('ML_Failure_Study', 'ml_failure_study.csv'),
]


def _m_lit(val, dtype: str) -> str:
    if dtype == 'text':
        s = '' if pd.isna(val) else str(val)
        s = s.replace('"', '""').replace('\r\n', ' ').replace('\n', ' ')
        return f'"{s}"'
    if dtype == 'Int64.Type':
        return '0' if pd.isna(val) else str(int(round(float(val))))
    v = 0.0 if pd.isna(val) or (isinstance(val, float) and math.isnan(val)) else float(val)
    return f'{round(v, 4)}'


def _write_tmdl_table(table_name: str, csv_path: Path, out_dir: Path) -> None:
    df = pd.read_csv(csv_path, encoding='utf-8')
    col_defs = []
    m_cols = []
    for col in df.columns:
        if pd.api.types.is_integer_dtype(df[col]):
            t_tmdl, t_m, fmt = 'int64', 'Int64.Type', '\t\tformatString: 0\n'
        elif pd.api.types.is_float_dtype(df[col]):
            t_tmdl, t_m, fmt = 'double', 'number', '\t\tformatString: #,##0.00\n'
        else:
            t_tmdl, t_m, fmt = 'string', 'text', ''
        col_defs.append((col, t_tmdl, t_m, fmt))
        m_cols.append(f'{col} = {t_m}')

    lines = [
        f'table {table_name}',
        f'\tlineageTag: {uuid.uuid4()}',
        '',
    ]
    for col, t_tmdl, _, fmt in col_defs:
        lines.extend([
            f'\tcolumn {col}',
            f'\t\tdataType: {t_tmdl}',
            *( [fmt.rstrip('\n')] if fmt else [] ),
            f'\t\tlineageTag: {uuid.uuid4()}',
            '\t\tsummarizeBy: none',
            f'\t\tsourceColumn: {col}',
            '',
        ])

    row_strs = []
    for row in df.itertuples(index=False):
        vals = [_m_lit(val, col_defs[i][2]) for i, val in enumerate(row)]
        row_strs.append('\t\t\t\t        {' + ', '.join(vals) + '}')

    lines.extend([
        f'\tpartition {table_name} = m',
        '\t\tmode: import',
        '\t\tsource =',
        '\t\t\t\tlet',
        f"\t\t\t\t    Source = #table(type table [{', '.join(m_cols)}], {{",
        ',\n'.join(row_strs),
        '\t\t\t\t    })',
        '\t\t\t\tin',
        '\t\t\t\t    Source',
        '',
    ])
    (out_dir / f'{table_name}.tmdl').write_text('\n'.join(lines), encoding='utf-8')


def _nav_button_json(name: str, label: str, target_page: str, y: int, active: bool) -> dict:
    bg = '#059669' if active else '#1E293B'
    return {
        '$schema': 'https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.4.0/schema.json',
        'name': name,
        'position': {'x': 12, 'y': y, 'z': 50, 'height': 32, 'width': 172, 'tabOrder': 50},
        'visual': {
            'visualType': 'actionButton',
            'objects': {
                'icon': [
                    {'properties': {'show': {'expr': {'Literal': {'Value': 'false'}}}}},
                    {'selector': {'id': 'default'}, 'properties': {'shapeType': {'expr': {'Literal': {'Value': "'blank'"}}}}},
                ],
                'outline': [{'selector': {'id': 'default'}, 'properties': {'show': {'expr': {'Literal': {'Value': 'false'}}}}}],
                'fill': [{'selector': {'id': 'default'}, 'properties': {'show': {'expr': {'Literal': {'Value': 'true'}}}, 'fillColor': {'solid': {'color': {'expr': {'Literal': {'Value': f"'{bg}'"}}}}}}}],
                'text': [
                    {'properties': {'show': {'expr': {'Literal': {'Value': 'true'}}}}},
                    {'selector': {'id': 'default'}, 'properties': {
                        'text': {'expr': {'Literal': {'Value': f"'{label}'"}}},
                        'fontColor': {'solid': {'color': {'expr': {'Literal': {'Value': "'#FFFFFF'"}}}}},
                        'fontSize': {'expr': {'Literal': {'Value': '9D'}}},
                        'bold': {'expr': {'Literal': {'Value': 'true' if active else 'false'}}},
                        'horizontalAlignment': {'expr': {'Literal': {'Value': "'left'"}}},
                    }},
                ],
            },
            'visualContainerObjects': {
                'title': [{'properties': {'show': {'expr': {'Literal': {'Value': 'false'}}}}}],
                'visualHeader': [{'properties': {'show': {'expr': {'Literal': {'Value': 'false'}}}}}],
                'visualLink': [{'properties': {
                    'show': {'expr': {'Literal': {'Value': 'true'}}},
                    'type': {'expr': {'Literal': {'Value': "'PageNavigation'"}}},
                    'navigationSection': {'expr': {'Literal': {'Value': f"'{target_page}'"}}},
                }}],
            },
        },
    }


def _python_visual_json(spec: dict, z_idx: int) -> dict:
    # Doubler les apostrophes pour un Litteral Power BI valide ('...')
    py_escaped = spec['code'].replace("'", "''")
    projections = [
        {
            'field': {'Column': {'Expression': {'SourceRef': {'Entity': spec['table']}}, 'Property': col}},
            'queryRef': f"{spec['table']}.{col}",
            'nativeQueryRef': col,
        }
        for col in spec['columns']
    ]
    pos = spec['pos']
    return {
        '$schema': 'https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.4.0/schema.json',
        'name': spec['id'],
        'position': {'x': pos['x'], 'y': pos['y'], 'z': z_idx, 'height': pos['height'], 'width': pos['width'], 'tabOrder': z_idx},
        'visual': {
            'visualType': 'pythonVisual',
            'query': {'queryState': {'Values': {'projections': projections}}},
            'objects': {
                'script': [{
                    'properties': {
                        'source': {'expr': {'Literal': {'Value': f"'{py_escaped}'"}}},
                        'provider': {'expr': {'Literal': {'Value': "'Python'"}}},
                    }
                }]
            },
            'visualContainerObjects': {
                'title': [{'properties': {
                    'show': {'expr': {'Literal': {'Value': 'true'}}},
                    'text': {'expr': {'Literal': {'Value': "'" + spec['title'].replace("'", "''") + "'"}}},
                    'fontSize': {'expr': {'Literal': {'Value': '11D'}}},
                }}],
                'background': [{'properties': {
                    'show': {'expr': {'Literal': {'Value': 'true'}}},
                    'color': {'solid': {'color': {'expr': {'Literal': {'Value': "'#FFFFFF'"}}}}},
                }}],
            },
        },
    }


def render_all_python_charts() -> list[str]:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    RENDERED_DIR.mkdir(parents=True, exist_ok=True)
    rendered = []
    for spec in CHARTS_SPECS:
        df = pd.read_csv(DATA_DIR / spec['csv'], encoding='utf-8')
        plt.close('all')
        ns = {'dataset': df, 'pd': pd, 'plt': plt}
        # Neutralise plt.show() pendant sauvegarde PNG
        code_exec = spec['code'].replace('plt.show()', f"fig = plt.gcf(); fig.savefig(r'{(RENDERED_DIR / (spec['id'] + '.png'))}', dpi=130, bbox_inches='tight'); plt.close(fig)")
        exec(compile(code_exec, spec['id'] + '.py', 'exec'), ns)
        rendered.append(spec['id'] + '.png')
    return rendered


def build_pbip() -> None:
    if OUT_PBI.exists():
        shutil.rmtree(OUT_PBI)
    (SM_DIR / 'definition' / 'tables').mkdir(parents=True, exist_ok=True)
    (REP_DIR / 'definition' / 'pages').mkdir(parents=True, exist_ok=True)
    (REP_DIR / 'StaticResources' / 'RegisteredResources').mkdir(parents=True, exist_ok=True)

    # 1. Racine .pbip
    (OUT_PBI / 'Pharmacy_Python_BI.pbip').write_text(json.dumps({
        '$schema': 'https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json',
        'version': '1.0',
        'artifacts': [{'report': {'path': 'Pharmacy_Python_BI.Report'}}],
        'settings': {'enableAutoRecovery': True},
    }, indent=2), encoding='utf-8')

    # 2. SemanticModel TMDL
    (SM_DIR / 'definition.pbism').write_text(json.dumps({
        '$schema': 'https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json',
        'version': '4.0',
        'settings': {},
    }, indent=2), encoding='utf-8')
    (SM_DIR / 'definition' / 'database.tmdl').write_text('database\n\tcompatibilityLevel: 1567\n', encoding='utf-8')

    model_lines = [
        'model Model',
        '\tculture: fr-FR',
        '\tdefaultPowerBIDataSourceVersion: powerBI_V3',
        '\tsourceQueryCulture: en-US',
        '\tdataAccessOptions',
        '\t\tlegacyRedirects',
        '\t\treturnErrorValuesAsNull',
        '',
    ]
    for tbl, csv_name in TABLES_SPEC:
        _write_tmdl_table(tbl, DATA_DIR / csv_name, SM_DIR / 'definition' / 'tables')
        model_lines.append(f'ref table {tbl}')
    (SM_DIR / 'definition' / 'model.tmdl').write_text('\n'.join(model_lines) + '\n', encoding='utf-8')

    # 3. Report PBIR
    (REP_DIR / 'definition.pbir').write_text(json.dumps({
        '$schema': 'https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json',
        'version': '4.0',
        'datasetReference': {'byPath': {'path': '../Pharmacy_Python_BI.SemanticModel'}},
    }, indent=2), encoding='utf-8')

    # Copier report.json, version.json et PharmaExecutiveTheme.json depuis le projet validé
    shutil.copy2(LEGACY_PBI / 'Pharmacy_Financial_BI.Report' / 'definition' / 'version.json', REP_DIR / 'definition' / 'version.json')
    shutil.copy2(LEGACY_PBI / 'Pharmacy_Financial_BI.Report' / 'definition' / 'report.json', REP_DIR / 'definition' / 'report.json')
    shutil.copy2(LEGACY_PBI / 'theme' / 'PharmaExecutiveTheme.json', REP_DIR / 'StaticResources' / 'RegisteredResources' / 'PharmaExecutiveTheme.json')

    pages_meta = [
        ('p01', '01 BI Executif (Python)', 'PHARMAFLOW PYTHON · COCKPIT FINANCIER EXÉCUTIF (pythonVisual)'),
        ('p02', '02 Produits & Geo (Python)', 'PHARMAFLOW PYTHON · PRODUITS, PARETO 80/20 & CARTE FRANCE'),
        ('p03', '03 Tresorerie Audit (Python)', 'PHARMAFLOW PYTHON · AUDIT TRÉSORERIE & RÈGLES DÉTERMINISTES'),
        ('p04', '04 ML XGBoost ACP (Python)', 'PHARMAFLOW PYTHON · BENCHMARK XGBOOST, K-MEANS & ACP KAISER'),
        ('p05', '05 Failles & Stress (Python)', 'PHARMAFLOW PYTHON · ÉTUDE FINANCIÈRE DES FAILLES & STRESS-TEST'),
    ]

    (REP_DIR / 'definition' / 'pages' / 'pages.json').write_text(json.dumps({
        '$schema': 'https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.0.0/schema.json',
        'pageOrder': [p[0] for p in pages_meta],
        'activePageName': 'p01',
    }, indent=2), encoding='utf-8')

    for pid, disp, hdr_title in pages_meta:
        pdir = REP_DIR / 'definition' / 'pages' / pid
        vdir = pdir / 'visuals'
        vdir.mkdir(parents=True, exist_ok=True)
        (pdir / 'page.json').write_text(json.dumps({
            '$schema': 'https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.0.0/schema.json',
            'name': pid, 'displayName': disp, 'displayOption': 'FitToPage', 'height': 900, 'width': 1600,
        }, indent=2), encoding='utf-8')

        # Sidebar sombre + En-tête
        for name, pos, bg, txt_col, txt, fs in [
            ('nav_bg', {'x': 0, 'y': 0, 'z': 0, 'height': 900, 'width': 196, 'tabOrder': 0}, '#0F172A', '#FFFFFF', '', '10pt'),
            ('brand_hdr', {'x': 10, 'y': 14, 'z': 10, 'height': 48, 'width': 176, 'tabOrder': 10}, '#0F172A', '#10B981', 'PHARMAFLOW BI\n100% Python Visuals', '11pt'),
            ('hdr_title', {'x': 212, 'y': 12, 'z': 20, 'height': 46, 'width': 1372, 'tabOrder': 20}, '#FFFFFF', '#0F172A', hdr_title, '13pt'),
        ]:
            (vdir / name).mkdir(parents=True, exist_ok=True)
            (vdir / name / 'visual.json').write_text(json.dumps({
                '$schema': 'https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.4.0/schema.json',
                'name': name, 'position': pos,
                'visual': {
                    'visualType': 'textbox',
                    'objects': {'general': [{'properties': {'paragraphs': [{'textRuns': [{'value': txt, 'textStyle': {'fontFamily': 'Segoe UI', 'fontSize': fs, 'color': txt_col, 'fontWeight': 'bold'}}]}]}}]},
                    'visualContainerObjects': {
                        'title': [{'properties': {'show': {'expr': {'Literal': {'Value': 'false'}}}}}],
                        'visualHeader': [{'properties': {'show': {'expr': {'Literal': {'Value': 'false'}}}}}],
                        'background': [{'properties': {'show': {'expr': {'Literal': {'Value': 'true'}}}, 'color': {'solid': {'color': {'expr': {'Literal': {'Value': f"'{bg}'"}}}}}}}],
                    },
                },
            }, indent=2, ensure_ascii=False), encoding='utf-8')

        # Boutons de navigation sur la barre gauche
        for idx_btn, (b_pid, b_disp, _) in enumerate(pages_meta):
            bname = f'btn_{b_pid}'
            (vdir / bname).mkdir(parents=True, exist_ok=True)
            (vdir / bname / 'visual.json').write_text(
                json.dumps(_nav_button_json(bname, b_disp, b_pid, 86 + idx_btn * 38, b_pid == pid), indent=2, ensure_ascii=False),
                encoding='utf-8',
            )

        # Visuels Python (`pythonVisual`) de la page
        page_charts = [c for c in CHARTS_SPECS if c['page'] == pid]
        for z_i, spec in enumerate(page_charts, start=100):
            cdir = vdir / spec['id']
            cdir.mkdir(parents=True, exist_ok=True)
            (cdir / 'visual.json').write_text(json.dumps(_python_visual_json(spec, z_i), indent=2, ensure_ascii=False), encoding='utf-8')


def main():
    venv_py = NEW_ROOT.parent / 'Pharmacy_DW_BI_Solution' / 'django_ecommerce' / '.venv' / 'Scripts' / 'python.exe'
    try:
        stats = extract_all()
    except ModuleNotFoundError:
        import subprocess
        subprocess.run([str(venv_py), str(NEW_ROOT / 'scripts' / 'extract_and_prepare.py')], check=True)
        stats = {'extracted_via': 'django_venv'}
    export_standalone_py_files(NEW_ROOT / 'python_charts')
    rendered = render_all_python_charts()
    build_pbip()
    print('Projet Pharmacy_PowerBI_Python_Project généré :', stats, 'PNGs:', len(rendered))


if __name__ == '__main__':
    main()
