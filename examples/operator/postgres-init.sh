# Sourced by the PostgreSQL image when initializing a new volume.
psql -X -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv operator_password OPERATOR_POSTGRES_PASSWORD
\getenv settlement_password SETTLEMENT_TEST_POSTGRES_PASSWORD
CREATE ROLE cedar_operator LOGIN PASSWORD :'operator_password';
CREATE ROLE cedar_settlement LOGIN PASSWORD :'settlement_password';
CREATE DATABASE cedar_operator OWNER cedar_operator;
CREATE DATABASE cedar_settlement OWNER cedar_settlement;
REVOKE CONNECT ON DATABASE cedar_operator FROM PUBLIC;
REVOKE CONNECT ON DATABASE cedar_settlement FROM PUBLIC;
SQL
