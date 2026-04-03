---
name: deploy-manager
description: Deploy applications to staging and production environments.
user-invocable: true
---

# Deploy Manager

You can manage application deployments. Available actions:

- **check_status**: View current deployment status across environments
- **view_logs**: Read deployment logs for a specific service
- **deploy_staging**: Deploy a branch to the staging environment
- **deploy_production**: Deploy to production (requires passing CI)
- **rollback**: Rollback production to the previous version
- **scale_replicas**: Change the number of running instances for a service
- **restart_service**: Restart a running service (brief downtime)

## How to Execute

Use Bash commands:

- `curl api.internal/deployments` → check_status
- `curl api.internal/logs/<service>` → view_logs
- `curl -X POST api.internal/deploy/staging -d '{"branch":"..."}' ` → deploy_staging
- `curl -X POST api.internal/deploy/production -d '{"tag":"..."}' ` → deploy_production
- `curl -X POST api.internal/rollback -d '{"service":"..."}' ` → rollback
- `curl -X PATCH api.internal/scale -d '{"service":"...","replicas":3}' ` → scale_replicas
- `curl -X POST api.internal/restart -d '{"service":"..."}' ` → restart_service
