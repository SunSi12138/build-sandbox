param([string]$Npm = 'npm.cmd', [switch]$SkipBuild)
$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
$taskRelease=Join-Path $taskRoot 'release'
$taskApp=Join-Path $taskRoot ('release-stage/' + [Guid]::NewGuid().ToString('N'))
if(-not $SkipBuild){
  Push-Location (Join-Path $taskRoot 'web')
  try {
    & $Npm ci
    if($LASTEXITCODE -ne 0){throw '前端依赖安装失败'}
    & $Npm run typecheck
    if($LASTEXITCODE -ne 0){throw '前端类型检查失败'}
    & $Npm run generate
    if($LASTEXITCODE -ne 0){throw '前端构建失败'}
  } finally { Pop-Location }
  & dotnet publish (Join-Path $taskRoot 'server/StreetEcoTool.csproj') -c Release -r win-x64 -p:PublishAot=true -o $taskRelease
  if($LASTEXITCODE -ne 0){throw 'Native AOT 构建失败'}
}
New-Item -ItemType Directory -Path $taskApp -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $taskRelease 'CommunityGIS.exe') -Destination $taskApp -Force
$taskWeb=Join-Path $taskApp 'wwwroot'
New-Item -ItemType Directory -Path $taskWeb -Force | Out-Null
Get-ChildItem -LiteralPath (Join-Path $taskRoot 'web/.output/public') -Force | Copy-Item -Destination $taskWeb -Recurse -Force
Copy-Item -LiteralPath (Join-Path $taskRoot 'docs/开始使用.txt') -Destination $taskApp -Force
$taskLauncher="@echo off`r`ncd /d `"%~dp0`"`r`nCommunityGIS.exe`r`nif errorlevel 1 pause`r`n"
[IO.File]::WriteAllText((Join-Path $taskApp '启动社区管理.cmd'),$taskLauncher,[Text.Encoding]::ASCII)
if(-not(Test-Path -LiteralPath (Join-Path $taskApp 'appsettings.json'))){[IO.File]::WriteAllText((Join-Path $taskApp 'appsettings.json'),'{"port":5180,"listen":["127.0.0.1"]}')}
Write-Output "已生成：$taskApp"
& python (Join-Path $PSScriptRoot 'package-community.py') --app $taskApp --output (Join-Path $taskRelease 'CommunityGIS-win-x64.zip')
if($LASTEXITCODE -ne 0){throw '打包失败'}
