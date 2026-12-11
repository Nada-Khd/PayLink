#!/bin/bash
set -euo pipefail

export SQLCMDPASSWORD="$MSSQL_SA_PASSWORD"

sqlcmd="/opt/mssql-tools18/bin/sqlcmd"

echo "Checking PayLink database..."

"$sqlcmd" -S db -U sa -C -b -d master -Q "
IF DB_ID('PayLink') IS NULL
    CREATE DATABASE PayLink;
"

table_count=$("$sqlcmd" -S db -U sa -C -b \
    -d PayLink -h -1 -W \
    -Q "SET NOCOUNT ON; SELECT COUNT(*) FROM sys.tables;" \
    | tr -d '[:space:]')

if [ "$table_count" = "0" ]; then
    echo "Initializing PayLink schema..."

    "$sqlcmd" -S db -U sa -C -b \
    -d PayLink -i /db/install.sql

elif [ "$table_count" = "18" ]; then
    echo "PayLink already contains 18 tables."

else
    echo "Unexpected table count: $table_count"
    echo "Manual database inspection required."
    exit 1
fi

"$sqlcmd" -S db -U sa -C -b -d PayLink -Q "
IF (SELECT COUNT(*) FROM sys.tables) <> 18
    THROW 50001, 'Schema initialization incomplete.', 1;
"

echo "PayLink database is ready."