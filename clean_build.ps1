# Remove as pastas build/ e dist/ de compilacoes anteriores antes do PyInstaller.
# Usa retentativa porque o OneDrive as vezes prende um lock momentaneo nesses
# arquivos logo apos sincronizar, causando "Acesso negado" no --clean do
# PyInstaller (shutil.rmtree).
foreach ($p in 'build', 'dist') {
    if (Test-Path $p) {
        for ($i = 0; $i -lt 5; $i++) {
            try {
                Remove-Item -Recurse -Force $p -ErrorAction Stop
                break
            } catch {
                Start-Sleep -Seconds 2
            }
        }
    }
}
