import os

if os.environ.get("DB_ENGINE", "").lower() == "mysql":
    import pymysql

    # Django 5.2 requires mysqlclient >= 2.2.1; expose compatible version_info via PyMySQL.
    pymysql.version_info = (2, 2, 7, "final", 0)
    pymysql.install_as_MySQLdb()
