-- Runs ONCE when the Postgres container is first created.
-- Temporal auto-setup manages its own databases (temporal, temporal_visibility).
-- We just add a separate database for OUR application data so the two never mix.
CREATE DATABASE order_supervisor;
