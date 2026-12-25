# Quality Data Warehouse Governance Policy

## Data Completeness and Null Rate Threshold
Core quality telemetry tables (including quality_telemetry) must maintain a null rate below 1% on mandatory fields such as module, sensor_latency_ms, and defect_code. Any pipeline partition exceeding the 1% null threshold triggers a data quality alert.

## Schema Drift and ETL Validation
All ETL pipelines ingesting vehicle test-bench or CI quality metrics must run schema validation checks prior to loading into the warehouse. Unexpected column removals or type mismatches must halt ingestion rather than silently coercing values.

## Read-Only Analytical Isolation
Automated AI agents and BI tools querying the quality data warehouse must connect using read-only credentials and execute only validated SELECT statements with row limits and query timeouts. Mutating DDL/DML operations from analytical agents are strictly blocked.

## Late-Arriving Telemetry and Watermarking
Streaming vehicle fleet uploads arriving up to 6 hours after their event timestamp are merged into the active partition via event-time watermarks. Out-of-order records delayed beyond the 6-hour watermark window must be routed to a dedicated quarantine partition for manual backfill review.

## PII Anonymization and VIN Hashing
Vehicle Identification Numbers (VIN), driver identifiers, and raw GPS coordinates must be anonymized before promotion into silver-tier analytical tables. VIN strings require salted SHA-256 hashing, and latitude/longitude coordinates must be truncated to geohash-5 precision.

## Data Lineage and Retention Lifecycle
Raw bronze telemetry partitions must be retained for 90 days in cold object storage before automated archival deletion. Curated silver and gold quality analytics tables must be retained for 3 years with automated column-level lineage metadata recorded in the data catalog.
