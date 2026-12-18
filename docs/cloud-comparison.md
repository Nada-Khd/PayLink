# Cloud Deployment Comparison

## Option 1: Local Docker Compose

This is the deployment approach implemented and demonstrated

during Phase 2.

Advantages:

- Low infrastructure cost.

- Reproducible development environment.

- Direct control over containers and database configuration.

- Suitable for academic demonstrations.

Disadvantages:

- Single-host dependency.

- Limited available resources.

- Manual responsibility for backups and host maintenance.

## Option 2: Cloud Virtual Machine

Deploy the existing Docker Compose environment on a cloud VM,

such as an Azure Virtual Machine or Amazon EC2 instance.

Advantages:

- Minimal architectural changes.

- Configurable CPU, memory and storage.

- Remote availability.

Disadvantages:

- Infrastructure maintenance remains the team's responsibility.

- Requires network security, monitoring and backup configuration.

- A single VM remains a potential point of failure.

## Option 3: Managed Containers and Managed SQL

Deploy application containers through a managed container platform

and use a managed SQL database.

An example is Azure Container Apps with Azure SQL Database.

Advantages:

- Independent application and worker scaling.

- Managed infrastructure and database capabilities.

- Improved monitoring and availability options.

Disadvantages:

- Higher operational cost and configuration complexity.

- Database compatibility and migration testing are required.

- Settlement-file storage must be redesigned or adapted.

- Requires secure secret management and network configuration.

## Comparison

| Criterion | Local Docker | Cloud VM | Managed Containers and SQL |
|---|---|---|---|
| Initial complexity | Low | Medium | Higher |
| Infrastructure maintenance | Manual | Manual | Partially managed |
| Scaling | Host limited | VM resizing | Independent service scaling |
| Availability | Single host | Configuration dependent | Managed options available |
| Cost | Existing hardware | VM and storage charges | Usage and database charges |
| Current implementation | Demonstrated | Proposed | Proposed |

## Recommendation

Local Docker Compose is appropriate for the current academic

submission because it has been implemented and tested.

A cloud VM provides a possible intermediate deployment option.

Managed containers and managed SQL are candidates for future

production evolution, subject to compatibility, security,

cost and performance evaluation.

No cloud deployment or cloud performance benchmark was completed

as part of the demonstrated Phase 2 implementation.
