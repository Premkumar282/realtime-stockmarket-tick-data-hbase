<#
.SYNOPSIS
    Safely starts Hadoop HDFS (if HBASE_MODE=hdfs) and Apache HBase 2.5.10-hadoop3 services.
.DESCRIPTION
    - Uses Java 8 explicitly (does not rely on global PATH where Java 25 may exist).
    - Generates runtime HBase config in data/hbase_conf/ from portable templates.
    - Checks whether each daemon is already running before starting it.
    - Never kills unrelated processes or formats HDFS.
#>

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

# Load .env variables into a dictionary
$Config = @{}
$EnvFile = Join-Path $ProjectRoot ".env"
if (-not (Test-Path $EnvFile)) {
    $EnvFile = Join-Path $ProjectRoot ".env.example"
}
Get-Content $EnvFile | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
        $parts = $line -split "=", 2
        $Config[$parts[0].Trim()] = $parts[1].Trim()
    }
}

$JavaHome = if ($Config["JAVA_HOME"]) { $Config["JAVA_HOME"] } else { "C:\Java\jdk1.8.0_501" }
$HadoopHome = if ($Config["HADOOP_HOME"]) { $Config["HADOOP_HOME"] } else { "C:\hadoopsetup\hadoop-3.2.4" }
$HBaseMode = if ($Config["HBASE_MODE"]) { $Config["HBASE_MODE"].ToLower() } else { "hdfs" }

# Auto-detect HBASE_HOME if left blank
$HBaseHome = $Config["HBASE_HOME"]
if (-not $HBaseHome) {
    $LocalTool = Join-Path $ProjectRoot "tools\hbase-2.5.10-hadoop3"
    if (Test-Path (Join-Path $LocalTool "bin\hbase.cmd")) {
        $HBaseHome = $LocalTool
    } else {
        throw "HBASE_HOME is not set in .env and tools\hbase-2.5.10-hadoop3 was not found."
    }
}

if (-not (Test-Path (Join-Path $JavaHome "bin\java.exe"))) {
    throw "Java 8 executable not found at $JavaHome\bin\java.exe"
}
if (-not (Test-Path (Join-Path $HBaseHome "bin\hbase.cmd"))) {
    throw "hbase.cmd not found at $HBaseHome\bin\hbase.cmd"
}

$ThriftPort = if ($Config["HBASE_THRIFT_PORT"]) { [int]$Config["HBASE_THRIFT_PORT"] } else { 9091 }
$ThriftInfoPort = if ($Config["HBASE_THRIFT_INFO_PORT"]) { [int]$Config["HBASE_THRIFT_INFO_PORT"] } else { 9096 }
$MasterPort = if ($Config["HBASE_MASTER_PORT"]) { [int]$Config["HBASE_MASTER_PORT"] } else { 16000 }
$MasterInfoPort = if ($Config["HBASE_MASTER_INFO_PORT"]) { [int]$Config["HBASE_MASTER_INFO_PORT"] } else { 16010 }
$RsPort = if ($Config["HBASE_REGIONSERVER_PORT"]) { [int]$Config["HBASE_REGIONSERVER_PORT"] } else { 16020 }
$RsInfoPort = if ($Config["HBASE_REGIONSERVER_INFO_PORT"]) { [int]$Config["HBASE_REGIONSERVER_INFO_PORT"] } else { 16030 }
$ZkPort = if ($Config["HBASE_ZOOKEEPER_PORT"]) { [int]$Config["HBASE_ZOOKEEPER_PORT"] } else { 2181 }
$HdfsRoot = if ($Config["HDFS_HBASE_ROOT"]) { $Config["HDFS_HBASE_ROOT"] } else { "hdfs://localhost:9820/hbase-stock-project" }

# Prepare runtime directories
$ConfRuntimeDir = Join-Path $ProjectRoot "data\hbase_conf"
$ZkDataDir = (Join-Path $ProjectRoot "data\zookeeper") -replace "\\", "/"
$TmpDir = (Join-Path $ProjectRoot "data\tmp") -replace "\\", "/"
$LocalRootDir = "file:///" + (((Join-Path $ProjectRoot "data\hbase_local") -replace "\\", "/") -replace " ", "%20")
$HadoopLogDir = Join-Path $ProjectRoot "logs\hadoop"
$HBaseLogDir = Join-Path $ProjectRoot "logs\hbase"

New-Item -ItemType Directory -Force -Path $ConfRuntimeDir, (Join-Path $ProjectRoot "data\zookeeper"), (Join-Path $ProjectRoot "data\tmp"), (Join-Path $ProjectRoot "data\hbase_local"), $HadoopLogDir, $HBaseLogDir | Out-Null

# Render portable HBase config into data/hbase_conf/
$TemplateDir = Join-Path $ProjectRoot "config\hbase"
Copy-Item (Join-Path $TemplateDir "core-site.xml") (Join-Path $ConfRuntimeDir "core-site.xml") -Force
Copy-Item (Join-Path $TemplateDir "hdfs-site.xml") (Join-Path $ConfRuntimeDir "hdfs-site.xml") -Force
Copy-Item (Join-Path $TemplateDir "log4j2.properties") (Join-Path $ConfRuntimeDir "log4j2.properties") -Force
Copy-Item (Join-Path $TemplateDir "regionservers") (Join-Path $ConfRuntimeDir "regionservers") -Force

$EnvTemplate = Get-Content (Join-Path $TemplateDir "hbase-env.template.cmd") -Raw
$EnvRendered = $EnvTemplate.Replace("__JAVA_HOME__", $JavaHome).Replace("__HADOOP_BIN__", (Join-Path $HadoopHome "bin"))
Set-Content -Path (Join-Path $ConfRuntimeDir "hbase-env.cmd") -Value $EnvRendered -Encoding ASCII

$SiteTemplate = Get-Content (Join-Path $TemplateDir "hbase-site.template.xml") -Raw
$IsHdfs = ($HBaseMode -eq "hdfs")
$SiteRendered = $SiteTemplate
$SiteRendered = $SiteRendered.Replace("__HBASE_ROOTDIR__", $(if ($IsHdfs) { $HdfsRoot } else { $LocalRootDir }))
$SiteRendered = $SiteRendered.Replace("__DISTRIBUTED__", $(if ($IsHdfs) { "true" } else { "false" }))
$SiteRendered = $SiteRendered.Replace("__ZOOKEEPER_PORT__", "$ZkPort")
$SiteRendered = $SiteRendered.Replace("__ZOOKEEPER_DATA_DIR__", $ZkDataDir)
$SiteRendered = $SiteRendered.Replace("__TMP_DIR__", $TmpDir)
$SiteRendered = $SiteRendered.Replace("__MASTER_PORT__", "$MasterPort")
$SiteRendered = $SiteRendered.Replace("__MASTER_INFO_PORT__", "$MasterInfoPort")
$SiteRendered = $SiteRendered.Replace("__REGIONSERVER_PORT__", "$RsPort")
$SiteRendered = $SiteRendered.Replace("__REGIONSERVER_INFO_PORT__", "$RsInfoPort")
$SiteRendered = $SiteRendered.Replace("__UNSAFE_STREAM_ENFORCE__", $(if ($IsHdfs) { "true" } else { "false" }))
Set-Content -Path (Join-Path $ConfRuntimeDir "hbase-site.xml") -Value $SiteRendered -Encoding UTF8

function Test-PortOpen {
    param([int]$Port)
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $iar = $client.BeginConnect("127.0.0.1", $Port, $null, $null)
        $wait = $iar.AsyncWaitHandle.WaitOne(400, $false)
        if ($wait -and $client.Connected) {
            $client.EndConnect($iar)
            return $true
        }
        return $false
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Wait-ForPort {
    param([int]$Port, [string]$Label, [int]$TimeoutSec = 120)
    $elapsed = 0
    while ($elapsed -lt $TimeoutSec) {
        if (Test-PortOpen -Port $Port) {
            Write-Host "[OK] $Label is listening on port $Port" -ForegroundColor Green
            return
        }
        Start-Sleep -Seconds 2
        $elapsed += 2
    }
    throw "Timed out waiting for $Label on port $Port."
}

function Test-JavaClassRunning {
    param([string]$ClassPattern)
    $procs = Get-CimInstance Win32_Process -Filter "Name='java.exe'" -ErrorAction SilentlyContinue
    foreach ($p in $procs) {
        if ($p.CommandLine -like "*$ClassPattern*") {
            return $true
        }
    }
    return $false
}

# Set process environment variables for child processes.
# Note: Hadoop's hadoop-config.cmd does not quote -Dhadoop.log.dir=%HADOOP_LOG_DIR%,
# so HADOOP_LOG_DIR must use a path without spaces (Start-Process still captures stdout/stderr under logs\hadoop).
$env:JAVA_HOME = $JavaHome
$env:HADOOP_HOME = $HadoopHome
$env:HBASE_HOME = $HBaseHome
$env:HBASE_CONF_DIR = $ConfRuntimeDir
$env:HBASE_LOG_DIR = $HBaseLogDir
$env:HADOOP_LOG_DIR = $(if ($HadoopLogDir -match "\s") { Join-Path $HadoopHome "logs" } else { $HadoopLogDir })

Write-Host "=== Starting Services (Mode: $HBaseMode | Java: $JavaHome) ===" -ForegroundColor Cyan

if ($IsHdfs) {
    if (-not (Test-JavaClassRunning "org.apache.hadoop.hdfs.server.namenode.NameNode")) {
        Write-Host "Starting Hadoop NameNode..." -ForegroundColor Yellow
        Start-Process -FilePath (Join-Path $HadoopHome "bin\hdfs.cmd") -ArgumentList "namenode" -RedirectStandardOutput (Join-Path $HadoopLogDir "namenode.out.log") -RedirectStandardError (Join-Path $HadoopLogDir "namenode.err.log") -WindowStyle Hidden
        Wait-ForPort -Port 9820 -Label "HDFS NameNode" -TimeoutSec 120
    } else {
        Write-Host "[SKIP] Hadoop NameNode already running." -ForegroundColor Green
    }

    if (-not (Test-JavaClassRunning "org.apache.hadoop.hdfs.server.datanode.DataNode")) {
        Write-Host "Starting Hadoop DataNode..." -ForegroundColor Yellow
        Start-Process -FilePath (Join-Path $HadoopHome "bin\hdfs.cmd") -ArgumentList "datanode" -RedirectStandardOutput (Join-Path $HadoopLogDir "datanode.out.log") -RedirectStandardError (Join-Path $HadoopLogDir "datanode.err.log") -WindowStyle Hidden
        Wait-ForPort -Port 9864 -Label "HDFS DataNode" -TimeoutSec 120
    } else {
        Write-Host "[SKIP] Hadoop DataNode already running." -ForegroundColor Green
    }

    # Wait briefly for safemode to leave if newly started
    & (Join-Path $HadoopHome "bin\hdfs.cmd") dfsadmin -safemode wait | Out-Null

    if (-not (Test-PortOpen -Port $ZkPort)) {
        Write-Host "Starting HBase ZooKeeper..." -ForegroundColor Yellow
        Start-Process -FilePath (Join-Path $HBaseHome "bin\hbase.cmd") -ArgumentList "zookeeper", "start" -RedirectStandardOutput (Join-Path $HBaseLogDir "zookeeper.out.log") -RedirectStandardError (Join-Path $HBaseLogDir "zookeeper.err.log") -WindowStyle Hidden
        Wait-ForPort -Port $ZkPort -Label "ZooKeeper" -TimeoutSec 120
    } else {
        Write-Host "[SKIP] ZooKeeper already listening on port $ZkPort." -ForegroundColor Green
    }

    if (-not (Test-PortOpen -Port $MasterInfoPort)) {
        Write-Host "Starting HBase Master..." -ForegroundColor Yellow
        Start-Process -FilePath (Join-Path $HBaseHome "bin\hbase.cmd") -ArgumentList "master", "start" -RedirectStandardOutput (Join-Path $HBaseLogDir "master.out.log") -RedirectStandardError (Join-Path $HBaseLogDir "master.err.log") -WindowStyle Hidden
        Wait-ForPort -Port $MasterInfoPort -Label "HBase Master (UI)" -TimeoutSec 120
    } else {
        Write-Host "[SKIP] HBase Master already listening on port $MasterInfoPort." -ForegroundColor Green
    }

    if (-not (Test-PortOpen -Port $RsInfoPort)) {
        Write-Host "Starting HBase RegionServer..." -ForegroundColor Yellow
        Start-Process -FilePath (Join-Path $HBaseHome "bin\hbase.cmd") -ArgumentList "regionserver", "start" -RedirectStandardOutput (Join-Path $HBaseLogDir "regionserver.out.log") -RedirectStandardError (Join-Path $HBaseLogDir "regionserver.err.log") -WindowStyle Hidden
        Wait-ForPort -Port $RsInfoPort -Label "HBase RegionServer (UI)" -TimeoutSec 120
    } else {
        Write-Host "[SKIP] HBase RegionServer already listening on port $RsInfoPort." -ForegroundColor Green
    }
} else {
    # Standalone mode: single HBase Master process embeds ZooKeeper & RegionServer
    if (-not (Test-PortOpen -Port $MasterInfoPort)) {
        Write-Host "Starting HBase Standalone Master..." -ForegroundColor Yellow
        Start-Process -FilePath (Join-Path $HBaseHome "bin\hbase.cmd") -ArgumentList "master", "start" -RedirectStandardOutput (Join-Path $HBaseLogDir "master.out.log") -RedirectStandardError (Join-Path $HBaseLogDir "master.err.log") -WindowStyle Hidden
        Wait-ForPort -Port $MasterInfoPort -Label "HBase Standalone UI" -TimeoutSec 120
    } else {
        Write-Host "[SKIP] HBase Standalone already running on port $MasterInfoPort." -ForegroundColor Green
    }
}

# Start ThriftServer for Python HappyBase client
if (-not (Test-PortOpen -Port $ThriftPort)) {
    Write-Host "Starting HBase Thrift Server on port $ThriftPort ..." -ForegroundColor Yellow
    Start-Process -FilePath (Join-Path $HBaseHome "bin\hbase.cmd") -ArgumentList "thrift", "start", "-p", "$ThriftPort", "--infoport", "$ThriftInfoPort" -RedirectStandardOutput (Join-Path $HBaseLogDir "thrift.out.log") -RedirectStandardError (Join-Path $HBaseLogDir "thrift.err.log") -WindowStyle Hidden
    Wait-ForPort -Port $ThriftPort -Label "HBase Thrift Server" -TimeoutSec 120
} else {
    Write-Host "[SKIP] HBase Thrift Server already listening on port $ThriftPort." -ForegroundColor Green
}

Write-Host "=== All required Big Data services are running! ===" -ForegroundColor Green
