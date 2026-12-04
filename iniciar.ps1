$proj   = $PSScriptRoot
$logDir = Join-Path $env:LOCALAPPDATA "reembolsos-jadlog"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir "streamlit.log"

Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -like "*streamlit*" } |
    ForEach-Object {
        Write-Host "encerrando PID $($_.ProcessId)"
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }

Get-NetTCPConnection -LocalPort 8501 -ErrorAction SilentlyContinue |
    ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 1

$py = Join-Path $proj ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }

Start-Process -FilePath $py `
    -ArgumentList "-m streamlit run main.py --server.headless true" `
    -WorkingDirectory $proj `
    -RedirectStandardOutput $log `
    -RedirectStandardError "$log.err" `
    -WindowStyle Hidden

for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 1
    try {
        $r = Invoke-WebRequest "http://localhost:8501/_stcore/health" -UseBasicParsing -TimeoutSec 2
        if ($r.Content.Trim() -eq "ok") {
            Write-Host "PRONTO: http://localhost:8501"
            Write-Host "log:   $log"
            Start-Process "http://localhost:8501"
            return
        }
    } catch { }
}

Write-Host "NAO SUBIU. Ultimas linhas:"
Get-Content $log       -Tail 40 -ErrorAction SilentlyContinue
Get-Content "$log.err" -Tail 40 -ErrorAction SilentlyContinue
