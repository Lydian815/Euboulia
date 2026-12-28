$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$source = Join-Path $PSScriptRoot 'Euboulia.cs'
$icon = Join-Path $PSScriptRoot 'Euboulia.ico'
$binary = Join-Path $PSScriptRoot 'Euboulia.exe'
if (!(Test-Path -LiteralPath $icon -PathType Leaf)) { throw 'Missing Euboulia.ico' }
& $compiler /nologo /target:winexe /platform:x64 /optimize+ /langversion:5 /codepage:65001 /warn:4 "/out:$binary" "/win32icon:$icon" /reference:System.dll /reference:System.Core.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll /reference:System.Runtime.Serialization.dll "/reference:$PSScriptRoot\Microsoft.Web.WebView2.Core.dll" "/reference:$PSScriptRoot\Microsoft.Web.WebView2.WinForms.dll" $source
if ($LASTEXITCODE -ne 0) {throw "C# compiler failed: $LASTEXITCODE"}
Get-Item -LiteralPath $binary | Select-Object FullName,Length,LastWriteTime
