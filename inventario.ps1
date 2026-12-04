# inventario.ps1 — SOMENTE LEITURA. Nao apaga, nao move, nao renomeia.
$Raiz  = $PSScriptRoot
$Csv   = Join-Path $Raiz "inventario.csv"
$Dup   = Join-Path $Raiz "duplicados.csv"

# pastas que nunca entram no levantamento (milhares de arquivos, nao sao seus)
$ignorar = @(
    [regex]::Escape((Join-Path $Raiz ".venv")),
    [regex]::Escape((Join-Path $Raiz "venv")),
    [regex]::Escape((Join-Path $Raiz "__pycache__")),
    [regex]::Escape((Join-Path $Raiz ".git")),
    [regex]::Escape((Join-Path $Raiz "node_modules"))
)

$arquivos = Get-ChildItem -Path $Raiz -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object { $p = $_.FullName; -not ($ignorar | Where-Object { $p -match $_ }) }

$linhas = foreach ($f in $arquivos) {
    [PSCustomObject]@{
        Nome       = $f.Name
        Extensao   = $f.Extension.ToLower()
        Pasta      = $f.DirectoryName.Replace($Raiz, '').TrimStart('\')
        MB         = [math]::Round($f.Length / 1MB, 3)
        Modificado = $f.LastWriteTime.ToString('yyyy-MM-dd')
        Hash       = (Get-FileHash $f.FullName -Algorithm MD5 -ErrorAction SilentlyContinue).Hash
    }
}

$linhas | Sort-Object Pasta, Nome | Export-Csv $Csv -NoTypeInformation -Encoding UTF8

# --- duplicados: mesmo conteudo, nomes ou pastas diferentes ---
$grupos = $linhas | Where-Object { $_.Hash } | Group-Object Hash | Where-Object { $_.Count -gt 1 }

$duplicados = foreach ($g in $grupos) {
    foreach ($item in $g.Group) {
        [PSCustomObject]@{
            Hash  = $g.Name.Substring(0,12)
            Nome  = $item.Nome
            Pasta = $item.Pasta
            MB    = $item.MB
            Modificado = $item.Modificado
        }
    }
}

if ($duplicados) {
    $duplicados | Export-Csv $Dup -NoTypeInformation -Encoding UTF8
} else {
    "Nenhum duplicado encontrado" | Set-Content $Dup -Encoding UTF8
}

# --- resumo na tela ---
Write-Host ""
Write-Host "=== RESUMO ===" -ForegroundColor Cyan
Write-Host ("Arquivos analisados : {0}" -f $linhas.Count)
Write-Host ("Espaco total        : {0:N2} MB" -f ($linhas | Measure-Object MB -Sum).Sum)
Write-Host ""

Write-Host "--- por extensao ---" -ForegroundColor Cyan
$linhas | Group-Object Extensao |
    Sort-Object Count -Descending |
    Select-Object @{n='Ext';e={$_.Name}}, Count,
                  @{n='MB';e={[math]::Round((($_.Group | Measure-Object MB -Sum).Sum),2)}} |
    Format-Table -AutoSize

Write-Host "--- possiveis arquivos de teste ---" -ForegroundColor Cyan
$padrao = '(_\d+\.)|(- ?copia)|(\bcopia\b)|(\bteste\b)|(\btest\b)|(\bnovo\b)|(\bbak\b)|(\.old$)|(\.orig$)|(\bv\d+\.)|(\.tmp$)|(~$)'
$linhas | Where-Object { $_.Nome -match $padrao } |
    Select-Object Nome, Pasta, MB, Modificado |
    Format-Table -AutoSize

Write-Host "--- duplicados ---" -ForegroundColor Cyan
if ($duplicados) {
    Write-Host ("{0} arquivos repetidos em {1} grupos" -f $duplicados.Count, $grupos.Count) -ForegroundColor Yellow
    $duplicados | Select-Object Hash, Nome, Pasta | Format-Table -AutoSize
} else {
    Write-Host "Nenhum" -ForegroundColor Green
}

Write-Host ""
Write-Host "Relatorios gerados:" -ForegroundColor Green
Write-Host "  $Csv"
Write-Host "  $Dup"