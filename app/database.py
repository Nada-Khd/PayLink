
import os

import psycopg


def get_connection():
    return psycopg.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.getenv("DB_NAME", "paylink_db"),
        user=os.getenv("DB_USER", "paylink"),
        password=os.environ["DB_PASSWORD"],
    )
