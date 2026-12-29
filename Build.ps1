[CmdletBinding()]
param([switch]$SkipCompile,[switch]$Package)
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$deps=Join-Path $root 'deps'
$vendor=Join-Path $deps 'vendor'
$target=Join-Path $root 'out/Euboulia'
$build=Join-Path $root 'build'
if (Test-Path -LiteralPath "$target/local") {throw 'Build into a clean output directory. Keep any local profile separate.'}
foreach($p in $target,$build,"$target/web"){New-Item -ItemType Directory -Path $p -Force | Out-Null}
foreach($name in 'WebView2Loader.dll','Microsoft.Web.WebView2.Core.dll','Microsoft.Web.WebView2.WinForms.dll','WebView2-LICENSE.txt','ZSTD-LICENSE.txt'){
    Copy-Item -LiteralPath "$deps/$name" -Destination $target
}
if (!(Test-Path "$target/runtime")) { Copy-Item "$deps/runtime" -Destination $target -Recurse }
Get-ChildItem "$root/app" -File | Where-Object Extension -In '.py','.ico','.cs','.eqt','.ps1' | Copy-Item -Destination $target
Get-ChildItem "$root/app/web" -File | Where-Object Extension -In '.css','.html','.svg','.png','.js' | Copy-Item -Destination "$target/web"
foreach ($name in 'LICENSE','README.md','CASH-FORMATS.md') {
    Copy-Item -LiteralPath "$root/$name" -Destination $target
}
New-Item -ItemType Directory -Path "$target/posters" -Force | Out-Null
Copy-Item -LiteralPath "$root/posters/Benchmarks.md" -Destination "$target/posters"
foreach ($lang in 'en','zh') {
    New-Item -ItemType Directory -Path "$target/posters/$lang" -Force | Out-Null
    foreach ($image in '00-cover','01-resources','02-zip','03-free','04-filters') {
        Copy-Item -LiteralPath "$root/posters/$lang/$image.png" -Destination "$target/posters/$lang"
    }
}
if (!$SkipCompile) {
    if (!(Get-Command cl.exe -ErrorAction SilentlyContinue)) {
        $pf=[Environment]::GetFolderPath('ProgramFilesX86')
        $vc=Get-ChildItem -Path "$pf\Microsoft Visual Studio\*\*\VC\Auxiliary\Build\vcvars64.bat" | Select-Object -Last 1
        if (!$vc) {throw 'Install MSVC for Windows x64.'}
        $vcvars=$vc.FullName
        $vars=& $env:ComSpec /d /c "call ""$vcvars"" >nul && set"
        if ($LASTEXITCODE -ne 0) {throw 'vcvars failed'}
        foreach($line in $vars) {
            $k=$line.IndexOf('=')
            if($k -gt 0){[Environment]::SetEnvironmentVariable($line.Substring(0,$k),$line.Substring($k+1),'Process')}
        }
    }
    Push-Location $build
    try {
        foreach($spec in 'euframe.c:euframe','euspeed.cpp:euspeed','fee_query.cpp:euquery_shares','equity.cpp:euequity'){
            $file,$lib=$spec.Split(':')
            $flags=@(if($file.EndsWith('.cpp')){@('/std:c++17','/EHsc')}else{@('/std:c11')})
            & cl.exe /nologo /O2 /MT @flags /W4 /utf-8 /LD /I "$vendor" "$root/src/$file" "$vendor/zstd.lib" bcrypt.lib /link "/OUT:$target/$lib.dll" "/IMPLIB:$lib.lib" /INCREMENTAL:NO /Brepro
            if ($LASTEXITCODE) { throw "Failed to compile $file" }
        }
    } finally { Pop-Location }
    & "$target/Build.ps1"
}
if ($Package) {
    if (!(Test-Path "$target/Euboulia.exe") -or !(Test-Path "$target/web/index.html")){throw 'Incomplete release'}
    if (Get-ChildItem $target -Recurse -Force | Where-Object { $_.Name -in @('local','.git','__pycache__') -or $_.Name -match '\.(db(-wal|-shm)?|sqlite.*|pyc|csv|share\d+|eq4|dpapi|log)$' }) {throw 'Private or generated files in package'}
    Compress-Archive -Path $target -DestinationPath "$root/out/Euboulia-Win64.zip" -Force
}
