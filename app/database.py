
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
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
