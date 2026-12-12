# Script d'export automatique des pages 07 et 08 depuis Power BI Desktop
# Executer avec la session Windows deverrouillee :
# powershell -ExecutionPolicy Bypass -File "C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_DW_BI_Solution\powerbi\export_ml_from_powerbi.ps1"

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms

Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Win32PbiExp {
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern void mouse_event(int dwFlags, int dx, int dy, int cButtons, int dwExtraInfo);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
}
"@

$pbiExe = "C:\Program Files\Microsoft Power BI Desktop\bin\PBIDesktop.exe"
if (-not (Test-Path $pbiExe)) {
    $storeExe = Get-ChildItem "C:\Program Files\WindowsApps\Microsoft.MicrosoftPowerBIDesktop_*\bin\pbidesktop.exe" -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
    if ($storeExe) { $pbiExe = $storeExe }
}
$pbip   = "C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_DW_BI_Solution\powerbi\Pharmacy_Financial_BI.pbip"
$rawDir = "C:\Users\balki\.gemini\antigravity\brain\67cca127-92bb-42f3-a435-67f9aef7269b\scratch\bi_clean"
$outDir = "C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_DW_BI_Solution\django_ecommerce\static\bi_exports"
$pyExe  = "C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_DW_BI_Solution\django_ecommerce\.venv\Scripts\python.exe"
New-Item -ItemType Directory -Force -Path $rawDir | Out-Null
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$proc = Start-Process $pbiExe -ArgumentList "`"$pbip`"" -PassThru
Write-Host "Ouverture de Power BI Desktop (PID=$($proc.Id))..."

$hwnd = [IntPtr]::Zero
for ($i = 0; $i -lt 45; $i++) {
    Start-Sleep -Seconds 2
    $wins = Get-Process PBIDesktop -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -match "Pharmacy_Financial_BI" }
    if ($wins) {
        $hwnd = $wins[0].MainWindowHandle
        break
    }
}
if ($hwnd -eq [IntPtr]::Zero) {
    Write-Error "Fenetre Power BI Desktop non detectee (session verrouillee ou delai depasse)."
    exit 1
}

[Win32PbiExp]::ShowWindow($hwnd, 3) | Out-Null
[Win32PbiExp]::SetForegroundWindow($hwnd) | Out-Null
Start-Sleep -Seconds 10

$rootEl = [System.Windows.Automation.AutomationElement]::FromHandle($hwnd)

function Click-Uia($pattern) {
    $all = $rootEl.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($el in $all) {
        $n = $el.Current.Name
        if ($n -and $n -match $pattern) {
            try { $el.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select(); return $true } catch {}
            try { $el.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke(); return $true } catch {}
            $r = $el.Current.BoundingRectangle
            if ($r.Width -gt 0 -and $r.Height -gt 0) {
                [Win32PbiExp]::SetCursorPos([int]($r.Left + $r.Width/2), [int]($r.Top + $r.Height/2))
                Start-Sleep -Milliseconds 120
                [Win32PbiExp]::mouse_event(0x0002, 0, 0, 0, 0)
                [Win32PbiExp]::mouse_event(0x0004, 0, 0, 0, 0)
                return $true
            }
        }
    }
    return $false
}

if (Click-Uia "^Apply changes$|^Appliquer les modifications$") {
    Write-Host "Actualisation des nouvelles tables ML en cours..."
    Start-Sleep -Seconds 12
}

function Save-Capture($pngPath) {
    [Win32PbiExp]::SetForegroundWindow($hwnd) | Out-Null
    Start-Sleep -Milliseconds 500
    $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bmp = New-Object System.Drawing.Bitmap($b.Width, $b.Height)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
    $g.Dispose()
    $bmp.Save($pngPath, [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
    Write-Host "Capture enregistree : $pngPath"
}

if (Click-Uia "07 ML Models|07  ML XGBoost") {
    Start-Sleep -Seconds 6
    Save-Capture (Join-Path $rawDir "p07.png")
}
if (Click-Uia "08 Clustering PCA|08  K-Means") {
    Start-Sleep -Seconds 6
    Save-Capture (Join-Path $rawDir "p08.png")
}
if (Click-Uia "09 Failles Parapharmacie|09  Failles") {
    Start-Sleep -Seconds 6
    Save-Capture (Join-Path $rawDir "p09.png")
}

& $pyExe -c @"
import os
from PIL import Image

IN_DIR = r'$rawDir'
OUT_DIR = r'$outDir'
im = Image.open(os.path.join(IN_DIR, 'p07.png')).convert('RGB')
W, H = im.size
px = im.load()
x0 = next(x for x in range(20, 250) if abs(px[x,500][0]-15)<=6 and abs(px[x,500][1]-23)<=6 and abs(px[x,500][2]-42)<=6)
y1 = next(y+1 for y in range(H-60, 500, -1) if abs(px[x0+3,y][0]-15)<=8 and abs(px[x0+3,y][1]-23)<=8 and abs(px[x0+3,y][2]-42)<=8)
x_sb = next(x for x in range(x0+20, 400) if px[x,500][0]>200 and px[x,500][1]>200 and px[x,500][2]>200)
s = (x_sb - x0) / 196.0
cw, ch = round(1600*s), round(900*s)
y0 = y1 - ch

for pid in ['p07', 'p08', 'p09']:
    p = os.path.join(IN_DIR, f'{pid}.png')
    if os.path.exists(p):
        src = Image.open(p).convert('RGB')
        src.crop((x0, int(y0 + 62*s), x0 + cw, y1)).save(os.path.join(OUT_DIR, f'{pid}_full.png'), optimize=True)

CROPS = [
    ('p07', 'p07_sup_bench.png', (212, 174, 1055, 518)),
    ('p07', 'p07_overfit.png',   (1067, 174, 1584, 518)),
    ('p07', 'p07_live_risk.png', (212, 530, 1055, 884)),
    ('p07', 'p07_tbl.png',       (1067, 530, 1584, 884)),
    ('p08', 'p08_elbow.png',     (212, 174, 890, 518)),
    ('p08', 'p08_clusters.png',  (902, 174, 1584, 518)),
    ('p08', 'p08_pca.png',       (212, 530, 890, 884)),
    ('p08', 'p08_apriori.png',   (902, 530, 1584, 884)),
    ('p09', 'p09_axes.png',      (212, 174, 890, 518)),
    ('p09', 'p09_stress.png',    (902, 174, 1584, 518)),
    ('p09', 'p09_segments.png',  (212, 530, 890, 884)),
    ('p09', 'p09_audit.png',     (902, 530, 1584, 884)),
]
for pid, name, (rx0, ry0, rx1, ry1) in CROPS:
    p = os.path.join(IN_DIR, f'{pid}.png')
    if os.path.exists(p):
        src = Image.open(p).convert('RGB')
        src.crop((int(x0+rx0*s), int(y0+ry0*s), int(x0+rx1*s), int(y0+ry1*s))).save(os.path.join(OUT_DIR, name), optimize=True)
print('Export Power BI ML termine vers', OUT_DIR)
"@
