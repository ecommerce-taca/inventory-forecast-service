$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$compose = Join-Path $root 'tests/e2e/compose.yml'
$project = 'forecast-e2e-' + [guid]::NewGuid().ToString('N').Substring(0,10)
$listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
$listener.Start()
$env:KAFKA_EXTERNAL_PORT = $listener.LocalEndpoint.Port.ToString()
$listener.Stop()
$python = Join-Path $root '.venv/Scripts/python.exe'
if (!(Test-Path $python)) { throw 'Create the service .venv and install dependencies first.' }
Push-Location $root
try {
  docker compose -p $project -f $compose up -d --wait --wait-timeout 240
  if ($LASTEXITCODE) { throw 'E2E infrastructure failed to start.' }
  function Get-E2ePort($service, $port) {
    $address = docker compose -p $project -f $compose port $service $port
    if ($LASTEXITCODE -or !$address) { throw "Cannot resolve $service port" }
    return ($address.Trim() -split ':')[-1]
  }
  $mysql = Get-E2ePort mysql 3306
  $redis = Get-E2ePort redis 6379
  $minio = Get-E2ePort minio 9000
  $env:MYSQL_DSN = "mysql+aiomysql://forecast:forecast@127.0.0.1:$mysql/forecastdb"
  $env:REDIS_URL = "redis://127.0.0.1:$redis/1"
  $env:KAFKA_BROKERS = "127.0.0.1:$env:KAFKA_EXTERNAL_PORT"
  $env:S3_ENDPOINT_URL = "http://127.0.0.1:$minio"
  $env:S3_BUCKET = 'taca-forecast'
  $env:AWS_ACCESS_KEY_ID = 'minio'
  $env:AWS_SECRET_ACCESS_KEY = 'minio-password'
  $env:ENVIRONMENT = 'test'
  $env:ENABLE_DEV_SIMULATOR = 'false'
  & $python -m scripts.e2e_verify
  if ($LASTEXITCODE) { throw "E2E verification failed with exit code $LASTEXITCODE." }
} finally {
  docker compose -p $project -f $compose down --remove-orphans
  Pop-Location
}
