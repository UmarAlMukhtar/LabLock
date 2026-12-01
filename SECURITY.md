# Security

LabLock is a makerspace reservations demo for synthetic people and equipment. The browser and agent propose operations. The application derives identity from authenticated context and authorizes the operation using stored state before committing changes. [Threat model](docs/threat-model.md) · [Reservation policies](docs/security-policies.md)

## Report a vulnerability

Use private vulnerability reporting on the repository when enabled, or contact the maintainer privately. Describe the affected revision, environment, expected boundary, and observed behavior using synthetic records. Keep credentials, private records and identifying log details out of reports.

## Operating context

Keep local demo accounts and SQLite state on loopback. Use authenticated cloud memberships, scoped IAM roles and the owned resource configuration for AWS deployments. Review live permissions and model routing before accepting real use. The deployed cloud and policy integration require account-specific verification. [AWS deployment](docs/aws-deployment.md)
