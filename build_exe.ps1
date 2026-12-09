param(
    [string]$PythonPath = "python"
)

$project = Split-Path -Parent $MyInvocation.MyCommand.Path
$output = Join-Path $project "dist"
$build = Join-Path $project "build"
$name = "Dashboard GRPC - Atualizacao Automatica"

& $PythonPath -m PyInstaller --noconfirm --onefile --console `
    --name $name `
    --paths $project `
    --add-data "$(Join-Path $project 'assets');assets" `
    --collect-all dash `
    --collect-all dash_bootstrap_components `
    --collect-all plotly `
    --collect-all duckdb `
    --collect-all truststore `
    --distpath $output `
    --workpath $build `
    --specpath $build `
    (Join-Path $project "launcher_prototipo.py")

if ($LASTEXITCODE -ne 0) {
    throw "O empacotamento do dashboard falhou."
}

# A chave local fica fora do executável e não é enviada ao Git.
foreach ($feedName in @(".procedimentos-feed-url", ".cartas-feed-url")) {
    $feedFile = Join-Path $project $feedName
    if (Test-Path -LiteralPath $feedFile) {
        Copy-Item -LiteralPath $feedFile -Destination (Join-Path $output $feedName) -Force
    }
}

Write-Host "Executável gerado: $(Join-Path $output "$name.exe")"
