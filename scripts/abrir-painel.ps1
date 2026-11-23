# Liga o painel numa janela propria e abre a pagina no navegador.
#
#   .\scripts\abrir-painel.ps1            painel dos projetos do corrin.toml
#   .\scripts\abrir-painel.ps1 -Demo      rodadas simuladas, com dados ficticios (porta 8766)
#
# Fechar a janela desliga so o painel: as coletas nao dependem dele.
param([switch]$Demo, [switch]$NestaJanela)

$raiz = Split-Path -Parent $PSScriptRoot

if (-not $NestaJanela) {
    $argumentos = @('-NoExit', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"", '-NestaJanela')
    if ($Demo) { $argumentos += '-Demo' }
    # Abre como aba do Windows Terminal (na janela dele que ja estiver aberta); sem ele, janela comum.
    if (Get-Command wt.exe -ErrorAction SilentlyContinue) {
        Start-Process wt.exe -ArgumentList (@('-w', '0', 'new-tab', '-d', "`"$raiz`"", 'powershell.exe') + $argumentos)
    } else {
        Start-Process powershell.exe -ArgumentList $argumentos -WorkingDirectory $raiz
    }
    return
}

$Host.UI.RawUI.WindowTitle = if ($Demo) { 'Corrin: painel de demonstracao' } else { 'NAO FECHAR - Corrin: painel do SEI' }
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONUTF8 = '1'
Set-Location $raiz
if ($Demo) { & uv run corrin --demo --porta 8766 --abrir } else { & uv run corrin --abrir }
