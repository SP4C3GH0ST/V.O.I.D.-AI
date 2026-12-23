-- Runs once when the data volume is first created.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE DATABASE void_test OWNER void;
\connect void_test
CREATE EXTENSION IF NOT EXISTS vector;
