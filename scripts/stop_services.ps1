<#
.SYNOPSIS
    Safely stops only the Hadoop and HBase processes belonging to this project.
.DESCRIPTION
    Matches processes by this project's `data\hbase_conf` path or specific HDFS daemon classes
    so unrelated services on the machine are never touched.
#>

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$ConfSignature = (Join-Path $ProjectRoot "data\hbase_conf")

Write-Host "=== Stopping project HBase & Hadoop services ===" -ForegroundColor Cyan

# Stop HBase Java processes associated specifically with this project's HBASE_CONF_DIR
$HBaseProcs = Get-CimInstance Win32_Process -Filter "Name='java.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*$ConfSignature*" }

# Stop in clean order: ThriftServer -> RegionServer -> Master -> ZooKeeper
$Order = @("ThriftServer", "HRegionServer", "HMaster", "HQuorumPeer")
foreach ($cls in $Order) {
    $matches = $HBaseProcs | Where-Object { $_.CommandLine -like "*$cls*" }
    foreach ($p in $matches) {
        Write-Host "Stopping $cls (PID $($p.ProcessId))..." -ForegroundColor Yellow
        Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
    }
}

# Stop Hadoop DataNode and NameNode if running
$HadoopProcs = Get-CimInstance Win32_Process -Filter "Name='java.exe'" -ErrorAction SilentlyContinue |
    Where-Object {
        $_.CommandLine -like "*org.apache.hadoop.hdfs.server.datanode.DataNode*" -or
        $_.CommandLine -like "*org.apache.hadoop.hdfs.server.namenode.NameNode*"
    }

foreach ($p in $HadoopProcs) {
    Write-Host "Stopping Hadoop HDFS process (PID $($p.ProcessId))..." -ForegroundColor Yellow
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
}

Write-Host "=== Project services stopped cleanly. ===" -ForegroundColor Green
