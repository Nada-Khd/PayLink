import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL

load_dotenv()

trusted_connection = (
    os.environ["DB_TRUSTED_CONNECTION"].lower() == "yes"
)

query = {
    "driver": os.environ["DB_DRIVER"],
    "TrustServerCertificate": os.environ[
        "DB_TRUST_SERVER_CERTIFICATE"
    ],
}

if trusted_connection:
    query["trusted_connection"] = "yes"

    database_url = URL.create(
        "mssql+pyodbc",
        host=os.environ["DB_SERVER"],
        database=os.environ["DB_NAME"],
        query=query,
    )

else:
    database_url = URL.create(
        "mssql+pyodbc",
        host=os.environ["DB_SERVER"],
        port=int(os.getenv("DB_PORT", "1433")),
        database=os.environ["DB_NAME"],
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        query=query,
    )

engine = create_engine(database_url)


@event.listens_for(engine, "connect")
def configure_sql_server_connection(
    dbapi_connection,
    connection_record,
):
    """Configure SQL Server sessions for indexed tables."""

    cursor = dbapi_connection.cursor()

    try:
        cursor.execute("""
            SET QUOTED_IDENTIFIER ON;
            SET ANSI_NULLS ON;
            SET ANSI_PADDING ON;
            SET ANSI_WARNINGS ON;
            SET CONCAT_NULL_YIELDS_NULL ON;
            SET ARITHABORT ON;
            SET NUMERIC_ROUNDABORT OFF;
        """)
    finally:
        cursor.close()